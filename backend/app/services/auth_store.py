from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import BusinessException
from app.core.security import create_access_token, hash_password
from app.db.mysql import get_session_factory
from app.models.user import User
from app.schemas.auth import AuthTokenResponse, UserProfile
from app.services import rbac_service, sys_config_service
from app.services.captcha_service import slider_captcha_engine
from app.services.session_service import session_service

# 本地开发环境且未启动 MySQL 时的内存降级用户仓库（全局唯一单例，仅开发/无库单元测试使用）
_dev_fallback_users: dict[int, dict[str, Any]] = {}
_dev_state = {"seq": 100}


def next_dev_fallback_user_id() -> int:
    _dev_state["seq"] += 1
    return _dev_state["seq"]


def _ensure_dev_fallback_seed() -> None:
    if 1 not in _dev_fallback_users:
        settings = get_settings()
        _dev_fallback_users[1] = {
            "id": 1,
            "username": settings.DEFAULT_ADMIN_USERNAME,
            "email": "admin@ailove.local",
            "canonical_email": "admin@ailove.local",
            "password_hash": hash_password(settings.DEFAULT_ADMIN_PASSWORD),
            "nickname": "系统管理员 (开发调试模式)",
            "role": "super_admin",
            "register_source": "system_bootstrap",
            "email_provider": "系统内置账号",
            "email_trust_score": 100,
            "is_active": True,
            "created_by": None,
            "last_login_at": None,
            "created_at": datetime.now(UTC).replace(tzinfo=None),
        }


def get_dev_fallback_users() -> dict[int, dict[str, Any]]:
    _ensure_dev_fallback_seed()
    return _dev_fallback_users


def validate_password_strength(password: str, *, min_length: int = 8) -> None:
    """密码强度校验：满足动态配置的最小长度，且同时包含字母和数字。"""
    min_len = max(6, int(min_length))
    if len(password) < min_len:
        raise BusinessException(f"密码长度至少为 {min_len} 位", code=40021)
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise BusinessException("密码必须同时包含字母和数字", code=40022)


def _to_user_profile(user: User, auth_mode: str = "mysql") -> UserProfile:
    return UserProfile(
        id=user.id,
        username=user.username,
        email=user.email,
        nickname=user.nickname or user.email.split("@", 1)[0],
        role=user.role,
        register_source=user.register_source,
        email_provider=user.email_provider,
        email_trust_score=user.email_trust_score,
        auth_mode=auth_mode,
    )


async def _enrich_profile_rbac(profile: UserProfile) -> UserProfile:
    """为 UserProfile 注入实时 RBAC 角色名称、管理入口标识与权限点列表。"""
    meta = await rbac_service.get_role_meta(profile.role)
    return profile.model_copy(
        update={
            "role_name": str(meta.get("name") or profile.role),
            "is_admin_portal": bool(meta.get("is_admin_portal")),
            "permissions": list(meta.get("permissions") or []),
        }
    )


async def _issue_web_token(
    profile: UserProfile,
    *,
    client_ip: str = "",
    user_agent: str = "",
) -> AuthTokenResponse:
    """签发动态有效期的 JWT 并在 Redis 注册多点设备会话。"""
    settings = get_settings()
    enriched = await _enrich_profile_rbac(profile)
    ttl_hours = await sys_config_service.get_int(
        "security.session_ttl_hours",
        default=max(1, settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES // 60),
    )
    expire_minutes = max(1, ttl_hours) * 60
    access_token, expires_in, jti = create_access_token(
        subject=str(enriched.id),
        user_type="admin" if enriched.is_admin_portal else "user",
        expires_minutes=expire_minutes,
        extra={
            "username": enriched.username or "",
            "email": enriched.email,
            "nickname": enriched.nickname,
            "role": enriched.role,
            "register_source": enriched.register_source,
            "email_provider": enriched.email_provider,
            "email_trust_score": enriched.email_trust_score,
            "auth_mode": enriched.auth_mode,
        },
    )
    sess = await session_service.create_session(
        user_id=enriched.id,
        jti=jti,
        role=enriched.role,
        ip=client_ip,
        user_agent=user_agent,
        ttl_seconds=expires_in,
    )
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        session_id=jti,
        expires_at=str(sess.get("expires_at", "")),
        user=enriched,
    )


async def _consume_captcha_or_raise(captcha_token: str, scene: str) -> dict[str, Any]:
    verified = await slider_captcha_engine.consume_verified_token(captcha_token, scene=scene)
    if verified is None:
        raise BusinessException(
            "滑动验证未通过或已失效，请重新完成拼图滑块验证",
            code=40010,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return verified


async def _find_user_by_email(email: str, canonical_email: str) -> dict[str, Any] | None:
    """按邮箱/归一化邮箱查找平台用户基础信息（兼容 MySQL 与开发降级内存库）。"""
    settings = get_settings()
    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(
                    select(User).where(
                        or_(
                            User.email == email,
                            User.canonical_email == canonical_email,
                        )
                    )
                )
            ).scalar_one_or_none()
            if user is None:
                return None
            return {
                "id": int(user.id),
                "email": user.email,
                "username": user.username,
                "is_active": bool(user.is_active),
            }
    except (SQLAlchemyError, OSError):
        if settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH:
            _ensure_dev_fallback_seed()
            for item in _dev_fallback_users.values():
                if item["email"] == email or item["canonical_email"] == canonical_email:
                    return {
                        "id": int(item["id"]),
                        "email": item["email"],
                        "username": item.get("username"),
                        "is_active": bool(item.get("is_active", True)),
                    }
            return None
        raise
