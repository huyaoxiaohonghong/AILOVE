from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import BusinessException
from app.core.security import create_access_token
from app.db.mysql import get_session_factory
from app.db.redis import get_redis
from app.models.wechat_user import WechatUser
from app.schemas.auth import MiniappUserProfile, WxLoginRequest, WxLoginResponse
from app.services import sys_config_service

logger = logging.getLogger(__name__)

# Redis 离线时的进程内小程序封禁缓存，确保无 Redis 环境下禁用同样即时生效
_mem_disabled_openids: set[str] = set()


def _miniapp_status_key(openid: str) -> str:
    return f"ailove:miniapp:status:{openid}"


async def set_miniapp_disabled_cache(openid: str, *, disabled: bool) -> None:
    """同步更新小程序用户封禁状态缓存（管理员封禁/解封时立即刷新）。"""
    clean = (openid or "").strip()
    if not clean:
        return
    if disabled:
        _mem_disabled_openids.add(clean)
    else:
        _mem_disabled_openids.discard(clean)
    try:
        redis = get_redis()
        await redis.set(
            _miniapp_status_key(clean),
            "0" if disabled else "1",
            ex=604800 if disabled else 300,
        )
    except Exception as exc:
        logger.debug("Redis miniapp status cache update skipped: %s", exc)


async def ensure_miniapp_user_active(payload: dict[str, Any]) -> None:
    """实时校验小程序用户未被管理员禁用（O(1) Redis 状态缓存 + MySQL 回源兜底）。"""
    openid = str(payload.get("openid") or "").strip()
    raw_sub = str(payload.get("sub") or "").strip()
    if openid and openid in _mem_disabled_openids:
        raise BusinessException(
            "当前微信账号已被禁用",
            code=40302,
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if openid:
        try:
            redis = get_redis()
            cached_status = await redis.get(_miniapp_status_key(openid))
            if cached_status == "0":
                raise BusinessException(
                    "当前微信账号已被禁用",
                    code=40302,
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if cached_status == "1":
                return
        except BusinessException:
            raise
        except Exception as exc:
            logger.debug("Redis miniapp status check fallback to DB: %s", exc)

    try:
        factory = get_session_factory()
        async with factory() as session:
            user: WechatUser | None = None
            if openid:
                user = (
                    await session.execute(select(WechatUser).where(WechatUser.openid == openid))
                ).scalar_one_or_none()
            elif raw_sub.isdigit() and int(raw_sub) > 0:
                user = await session.get(WechatUser, int(raw_sub))
            if user is not None:
                is_disabled = int(user.status) == 0
                await set_miniapp_disabled_cache(user.openid, disabled=is_disabled)
                if is_disabled:
                    raise BusinessException(
                        "当前微信账号已被禁用",
                        code=40302,
                        status_code=status.HTTP_403_FORBIDDEN,
                    )
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("Miniapp active check DB fallback skipped: %s", exc)


async def _exchange_wx_code(code: str) -> tuple[str, str | None, bool]:
    """调用微信 jscode2session 换取 openid/unionid；未配置 AppSecret 时在开发环境生成模拟 openid。"""
    settings = get_settings()
    if settings.is_wechat_configured:
        url = "https://api.weixin.qq.com/sns/jscode2session"
        params = {
            "appid": settings.WECHAT_APP_ID,
            "secret": settings.WECHAT_APP_SECRET,
            "js_code": code,
            "grant_type": "authorization_code",
        }
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            payload = resp.json()

        if payload.get("errcode", 0) != 0:
            raise BusinessException(
                f"微信登录凭证校验失败: {payload.get('errmsg', 'unknown error')}",
                code=40102,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        openid = payload.get("openid")
        if not openid:
            raise BusinessException(
                "未获取到微信 OpenID",
                code=40103,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return openid, payload.get("unionid"), False

    if not settings.is_development:
        raise BusinessException(
            "服务端尚未配置微信小程序 AppID/AppSecret",
            code=50002,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]
    return f"dev_openid_{digest}", None, True


async def login_wechat_user(req: WxLoginRequest) -> WxLoginResponse:
    """微信小程序登录，支持真实微信凭证交换及本地开发模拟登录。"""
    openid, unionid, is_mock_wx = await _exchange_wx_code(req.code)
    now = datetime.now(UTC).replace(tzinfo=None)
    nickname = req.nickname or f"微信用户_{openid[-4:]}"
    avatar_url = req.avatar_url or ""
    invite_required = await sys_config_service.get_bool(
        "registration.invite_code_required", default=False
    )
    raw_invite = (req.invite_code or "").strip()

    user_profile: MiniappUserProfile | None = None
    db_handled = False

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(select(WechatUser).where(WechatUser.openid == openid))
            user = result.scalar_one_or_none()
            if user is not None and user.status == 0:
                await set_miniapp_disabled_cache(openid, disabled=True)
                raise BusinessException(
                    "当前微信账号已被禁用",
                    code=40302,
                    status_code=status.HTTP_403_FORBIDDEN,
                )

            verified_by_code = False
            if raw_invite and (user is None or not user.invite_verified):
                from app.services import invite_code_service  # noqa: PLC0415

                await invite_code_service.verify_and_consume_invite_code(raw_invite)
                verified_by_code = True

            default_verified = (not invite_required) or verified_by_code
            if user is None:
                user = WechatUser(
                    openid=openid,
                    unionid=unionid,
                    nickname=nickname,
                    avatar_url=avatar_url,
                    status=1,
                    invite_verified=default_verified,
                    last_login_at=now,
                )
                session.add(user)
                await session.flush()
            else:
                if req.nickname:
                    user.nickname = req.nickname
                if req.avatar_url:
                    user.avatar_url = req.avatar_url
                if unionid and not user.unionid:
                    user.unionid = unionid
                if verified_by_code and not user.invite_verified:
                    user.invite_verified = True
                user.last_login_at = now

            await session.commit()
            await set_miniapp_disabled_cache(user.openid, disabled=False)
            user_profile = MiniappUserProfile(
                id=user.id,
                openid=user.openid,
                nickname=user.nickname,
                avatar_url=user.avatar_url,
                phone=user.phone,
                status=user.status,
                invite_verified=bool(user.invite_verified) if invite_required else True,
                invite_required=invite_required,
            )
            db_handled = True
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("WeChat login DB persistence skipped (MySQL unavailable): %s", exc)

    if not db_handled or user_profile is None:
        if openid in _mem_disabled_openids:
            raise BusinessException(
                "当前微信账号已被禁用",
                code=40302,
                status_code=status.HTTP_403_FORBIDDEN,
            )
        verified_by_code = False
        if raw_invite:
            from app.services import invite_code_service  # noqa: PLC0415

            await invite_code_service.verify_and_consume_invite_code(raw_invite)
            verified_by_code = True
        user_profile = MiniappUserProfile(
            id=0,
            openid=openid,
            nickname=nickname,
            avatar_url=avatar_url,
            status=1,
            invite_verified=(not invite_required) or verified_by_code,
            invite_required=invite_required,
        )

    token, expires_in, _ = create_access_token(
        subject=str(user_profile.id or openid),
        user_type="miniapp",
        extra={
            "openid": user_profile.openid,
            "nickname": user_profile.nickname,
            "avatar_url": user_profile.avatar_url,
            "invite_verified": user_profile.invite_verified,
        },
    )
    return WxLoginResponse(
        access_token=token,
        expires_in=expires_in,
        user=user_profile,
        is_mock_wx=is_mock_wx,
    )
