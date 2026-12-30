from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import get_current_miniapp_user
from app.core.exceptions import BusinessException
from app.core.rate_limit import rate_limit
from app.db.mysql import get_session_factory
from app.models.wechat_user import WechatUser
from app.schemas.auth import MiniappProfileUpdateRequest, MiniappVerifyInviteRequest
from app.schemas.common import ok
from app.services import invite_code_service, sys_config_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/user", tags=["小程序-用户"])

# MySQL 离线时的小程序资料内存缓存（仅本地开发调试）
_mem_miniapp_profiles: dict[str, dict[str, Any]] = {}


def _fallback_profile(
    current_user: dict[str, Any], *, invite_required: bool = False
) -> dict[str, Any]:
    openid = str(current_user.get("openid", ""))
    cached = _mem_miniapp_profiles.get(openid)
    if cached:
        res = dict(cached)
        res["invite_required"] = invite_required
        if not invite_required:
            res["invite_verified"] = True
        return res
    raw_sub = str(current_user.get("sub", "0"))
    verified = True if not invite_required else bool(current_user.get("invite_verified", False))
    return {
        "id": int(raw_sub) if raw_sub.isdigit() else 0,
        "openid": openid,
        "nickname": str(current_user.get("nickname") or "微信用户"),
        "avatar_url": str(current_user.get("avatar_url") or ""),
        "status": 1,
        "invite_verified": verified,
        "invite_required": invite_required,
    }


@router.get("/profile", summary="获取当前小程序用户最新资料")
async def get_miniapp_profile(
    current_user: dict[str, Any] = Depends(get_current_miniapp_user),
):
    openid = str(current_user.get("openid", ""))
    invite_required = await sys_config_service.get_bool(
        "registration.invite_code_required", default=False
    )
    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(select(WechatUser).where(WechatUser.openid == openid))
            ).scalar_one_or_none()
            if user is not None:
                return ok(
                    {
                        "id": user.id,
                        "openid": user.openid,
                        "nickname": user.nickname or "微信用户",
                        "avatar_url": user.avatar_url or "",
                        "phone": user.phone,
                        "status": user.status,
                        "invite_verified": bool(user.invite_verified) if invite_required else True,
                        "invite_required": invite_required,
                    }
                )
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("Miniapp profile DB read fallback: %s", exc)
    return ok(_fallback_profile(current_user, invite_required=invite_required))


@router.patch("/profile", summary="更新当前小程序用户昵称或头像")
async def update_miniapp_profile(
    req: MiniappProfileUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_miniapp_user),
):
    if req.nickname is None and req.avatar_url is None:
        raise BusinessException(
            "请提供需要更新的昵称或头像",
            code=40062,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    openid = str(current_user.get("openid", ""))
    clean_nick = req.nickname.strip()[:64] if req.nickname is not None else None
    clean_avatar = req.avatar_url.strip()[:512] if req.avatar_url is not None else None
    if clean_avatar:
        if any(ch.isspace() for ch in clean_avatar) or not clean_avatar.startswith(
            ("https://", "http://", "/")
        ):
            raise BusinessException(
                "头像地址格式无效，仅支持 http(s):// 或站内路径",
                code=40063,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(select(WechatUser).where(WechatUser.openid == openid))
            ).scalar_one_or_none()
            if user is not None:
                if clean_nick is not None:
                    user.nickname = clean_nick or "微信用户"
                if clean_avatar is not None:
                    user.avatar_url = clean_avatar
                await session.commit()
                return ok(
                    {
                        "id": user.id,
                        "openid": user.openid,
                        "nickname": user.nickname,
                        "avatar_url": user.avatar_url or "",
                        "phone": user.phone,
                        "status": user.status,
                    },
                    message="个人资料已更新",
                )
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("Miniapp profile DB write fallback: %s", exc)

    prof = _fallback_profile(current_user)
    if clean_nick is not None:
        prof["nickname"] = clean_nick or "微信用户"
    if clean_avatar is not None:
        prof["avatar_url"] = clean_avatar
    if openid:
        _mem_miniapp_profiles[openid] = prof
    return ok(prof, message="个人资料已更新")


@router.post(
    "/verify-invite",
    summary="核销小圈子内测邀请码并激活小程序 AI 权限",
    dependencies=[
        Depends(rate_limit("verify_invite", limit=10, window_seconds=60, by_user=True))
    ],
)
async def verify_miniapp_invite_code(
    req: MiniappVerifyInviteRequest,
    current_user: dict[str, Any] = Depends(get_current_miniapp_user),
):
    openid = str(current_user.get("openid", ""))
    invite_required = await sys_config_service.get_bool(
        "registration.invite_code_required", default=False
    )

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(select(WechatUser).where(WechatUser.openid == openid))
            ).scalar_one_or_none()
            if user is not None:
                if not user.invite_verified:
                    await invite_code_service.verify_and_consume_invite_code(req.invite_code)
                    user.invite_verified = True
                    await session.commit()
                return ok(
                    {
                        "id": user.id,
                        "openid": user.openid,
                        "nickname": user.nickname or "微信用户",
                        "avatar_url": user.avatar_url or "",
                        "phone": user.phone,
                        "status": user.status,
                        "invite_verified": True,
                        "invite_required": invite_required,
                    },
                    message="邀请码核销成功，欢迎加入 AILOVE",
                )
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("Miniapp invite DB update fallback: %s", exc)

    cached_mem = _mem_miniapp_profiles.get(openid)
    if not (cached_mem and cached_mem.get("invite_verified")):
        await invite_code_service.verify_and_consume_invite_code(req.invite_code)
    prof = _fallback_profile(current_user, invite_required=invite_required)
    prof["invite_verified"] = True
    if openid:
        _mem_miniapp_profiles[openid] = prof
    return ok(prof, message="邀请码核销成功，欢迎加入 AILOVE")
