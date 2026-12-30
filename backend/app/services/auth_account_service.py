from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import BusinessException
from app.core.security import hash_password, verify_password
from app.db.mysql import get_session_factory
from app.models.user import User
from app.schemas.account import AccountItem, AdminCreateAccountRequest
from app.schemas.auth import ChangePasswordRequest, ResetPasswordRequest, UserProfile
from app.services import email_service, rbac_service, sys_config_service
from app.services.auth_store import (
    _dev_fallback_users,
    _ensure_dev_fallback_seed,
    _enrich_profile_rbac,
    _to_user_profile,
    get_dev_fallback_users,
    next_dev_fallback_user_id,
    validate_password_strength,
)
from app.services.email_validator import email_trust_analyzer
from app.services.session_service import (
    login_rate_limiter,
    record_login_log,
    session_service,
)

logger = logging.getLogger(__name__)


async def get_fresh_user_profile(
    user_id: int, fallback_payload: dict[str, Any]
) -> UserProfile:
    """优先从数据库加载最新个人资料（确保跨设备修改昵称或变更角色后实时同步权限）。"""
    try:
        factory = get_session_factory()
        async with factory() as session:
            user = await session.get(User, user_id)
            if user is not None:
                return await _enrich_profile_rbac(_to_user_profile(user, auth_mode="mysql"))
    except (SQLAlchemyError, OSError):
        mem = get_dev_fallback_users().get(user_id)
        if mem is not None:
            return await _enrich_profile_rbac(
                UserProfile(
                    id=mem["id"],
                    username=mem["username"],
                    email=mem["email"],
                    nickname=mem["nickname"],
                    role=mem["role"],
                    register_source=mem["register_source"],
                    email_provider=mem["email_provider"],
                    email_trust_score=mem["email_trust_score"],
                    auth_mode="dev-fallback",
                )
            )

    return await _enrich_profile_rbac(
        UserProfile(
            id=user_id,
            username=str(fallback_payload.get("username", "")) or None,
            email=str(fallback_payload.get("email", "")),
            nickname=str(fallback_payload.get("nickname", "")),
            role=str(fallback_payload.get("role", "user")),
            register_source=str(fallback_payload.get("register_source", "email_register")),
            email_provider=str(fallback_payload.get("email_provider", "")),
            email_trust_score=int(fallback_payload.get("email_trust_score", 100)),
            auth_mode=str(fallback_payload.get("auth_mode", "mysql")),
        )
    )


async def update_own_profile(user_id: int, nickname: str) -> UserProfile:
    """用户修改自己的昵称。"""
    clean_nick = nickname.strip()
    if not clean_nick:
        raise BusinessException("昵称不能为空", code=40024)
    settings = get_settings()

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise BusinessException(
                    "用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                )
            user.nickname = clean_nick
            await session.commit()
            return await _enrich_profile_rbac(_to_user_profile(user, auth_mode="mysql"))
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        if settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH:
            mem = get_dev_fallback_users().get(user_id)
            if mem is None:
                raise BusinessException(
                    "用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                ) from exc
            mem["nickname"] = clean_nick
            return await _enrich_profile_rbac(
                UserProfile(
                    id=mem["id"],
                    username=mem["username"],
                    email=mem["email"],
                    nickname=mem["nickname"],
                    role=mem["role"],
                    register_source=mem["register_source"],
                    email_provider=mem["email_provider"],
                    email_trust_score=mem["email_trust_score"],
                    auth_mode="dev-fallback",
                )
            )
        raise BusinessException(
            "数据库暂不可用", code=50301, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        ) from exc


async def change_own_password(
    user_id: int,
    req: ChangePasswordRequest,
    current_jti: str,
) -> dict[str, Any]:
    """用户自助修改密码，并可选择自动下线其他在线设备。"""
    min_pwd_len = await sys_config_service.get_int("security.password_min_length", default=8)
    validate_password_strength(req.new_password, min_length=min_pwd_len)
    if req.current_password == req.new_password:
        raise BusinessException("新密码不能与当前密码相同", code=40025)

    settings = get_settings()
    new_hash = hash_password(req.new_password)

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise BusinessException(
                    "用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                )
            if not verify_password(req.current_password, user.password_hash):
                raise BusinessException("当前原密码输入错误", code=40026)
            user.password_hash = new_hash
            await session.commit()
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        if settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH:
            mem = get_dev_fallback_users().get(user_id)
            if mem is None:
                raise BusinessException(
                    "用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                ) from exc
            if not verify_password(req.current_password, mem["password_hash"]):
                raise BusinessException("当前原密码输入错误", code=40026) from exc
            mem["password_hash"] = new_hash
        else:
            raise BusinessException(
                "数据库暂不可用", code=50301, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
            ) from exc

    revoked_others = 0
    if req.logout_other_devices:
        revoked_others = await session_service.revoke_other_sessions(
            user_id=user_id, keep_jti=current_jti
        )
    return {"changed": True, "revoked_other_devices": revoked_others}


async def reset_password_by_email(
    req: ResetPasswordRequest,
    *,
    client_ip: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    """通过邮箱一次性验证码重置登录密码，并自动下线全部旧会话与解除锁定。"""
    analysis = await email_trust_analyzer.analyze(
        req.email, check_mx=False, strict_registration=False
    )
    if analysis.category in {"invalid_syntax", "homograph_attack"}:
        raise BusinessException(analysis.summary, code=40020)

    min_pwd_len = await sys_config_service.get_int("security.password_min_length", default=8)
    validate_password_strength(req.new_password, min_length=min_pwd_len)

    settings = get_settings()
    new_hash = hash_password(req.new_password)
    target_user_id = 0
    target_email = analysis.email
    target_username: str | None = None

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(
                    select(User).where(
                        or_(
                            User.email == analysis.email,
                            User.canonical_email == analysis.canonical_email,
                        )
                    )
                )
            ).scalar_one_or_none()
            if user is None:
                raise BusinessException(
                    "该邮箱尚未注册账号",
                    code=40401,
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            if not user.is_active:
                raise BusinessException(
                    "该账号已被禁用，请联系管理员处理",
                    code=40302,
                    status_code=status.HTTP_403_FORBIDDEN,
                )

            await email_service.verify_and_consume_code(
                canonical_email=analysis.canonical_email,
                scene="reset_password",
                submitted_code=req.email_code,
            )
            user.password_hash = new_hash
            await session.commit()
            target_user_id = int(user.id)
            target_email = user.email
            target_username = user.username
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        if settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH:
            _ensure_dev_fallback_seed()
            matched = next(
                (
                    item
                    for item in _dev_fallback_users.values()
                    if item["email"] == analysis.email
                    or item["canonical_email"] == analysis.canonical_email
                ),
                None,
            )
            if matched is None:
                raise BusinessException(
                    "该邮箱尚未注册账号",
                    code=40401,
                    status_code=status.HTTP_404_NOT_FOUND,
                ) from exc
            if not matched.get("is_active", True):
                raise BusinessException(
                    "该账号已被禁用，请联系管理员处理",
                    code=40302,
                    status_code=status.HTTP_403_FORBIDDEN,
                ) from exc

            await email_service.verify_and_consume_code(
                canonical_email=analysis.canonical_email,
                scene="reset_password",
                submitted_code=req.email_code,
            )
            matched["password_hash"] = new_hash
            target_user_id = int(matched["id"])
            target_email = matched["email"]
            target_username = matched.get("username")
        else:
            raise BusinessException(
                "数据库暂不可用",
                code=50301,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

    revoked_count = await session_service.revoke_all_sessions(target_user_id)
    await login_rate_limiter.clear_failures(f"uid:{target_user_id}")
    await login_rate_limiter.clear_failures(analysis.canonical_email.lower())
    await login_rate_limiter.clear_failures(target_email.lower())
    if target_username:
        await login_rate_limiter.clear_failures(target_username.lower())
    await record_login_log(
        user_id=target_user_id,
        account=target_email,
        ip=client_ip,
        user_agent=user_agent,
        status="success",
        fail_reason="email_password_reset",
    )
    return {
        "reset": True,
        "email": target_email,
        "revoked_sessions": revoked_count,
    }


async def admin_create_account(
    req: AdminCreateAccountRequest,
    creator_admin_id: int,
    creator_role: str = "super_admin",
) -> AccountItem:
    """管理员后台直接分配创建用户账号（支持默认正规邮箱校验或显式允许内部邮箱，并校验目标 RBAC 角色）。"""
    settings = get_settings()
    target_role = req.role.strip()
    role_meta = await rbac_service.get_role_meta(target_role)
    if not role_meta.get("id") and target_role not in {"super_admin", "admin", "operator", "user"}:
        raise BusinessException(f"目标角色「{target_role}」不存在", code=40068)
    if not role_meta.get("is_enabled"):
        raise BusinessException(f"目标角色「{target_role}」不存在或已禁用", code=40068)
    if target_role == "super_admin" and creator_role != "super_admin":
        raise BusinessException("仅超级管理员可分配创建超级管理员账号", code=40301, status_code=403)

    min_pwd_len = await sys_config_service.get_int("security.password_min_length", default=8)
    validate_password_strength(req.password, min_length=min_pwd_len)

    analysis = await email_trust_analyzer.analyze(
        req.email,
        check_mx=True,
        strict_registration=not req.allow_non_mainstream_email,
    )
    if analysis.category in {"invalid_syntax", "homograph_attack"}:
        raise BusinessException(analysis.summary, code=40020)
    if not req.allow_non_mainstream_email and not analysis.allowed:
        raise BusinessException(
            f"{analysis.summary}（如需为内部成员分配域名邮箱，请勾选「允许分配非常规/域名邮箱」）",
            code=40020,
        )

    username = (req.username or "").strip() or None
    if username and not re.match(r"^[A-Za-z0-9_.-]{3,32}$", username):
        raise BusinessException("用户名须为 3~32 位字母、数字、点、下划线或连字符", code=40023)

    pwd_hash = hash_password(req.password)
    now = datetime.now(UTC).replace(tzinfo=None)

    try:
        factory = get_session_factory()
        async with factory() as session:
            conds = [
                User.email == analysis.email,
                User.canonical_email == analysis.canonical_email,
            ]
            if username:
                conds.append(User.username == username)
            existing = (await session.execute(select(User).where(or_(*conds)))).scalar_one_or_none()
            if existing is not None:
                raise BusinessException(
                    "邮箱或用户名已存在，请更换后重试",
                    code=40901,
                    status_code=status.HTTP_409_CONFLICT,
                )

            user = User(
                username=username,
                email=analysis.email,
                canonical_email=analysis.canonical_email,
                password_hash=pwd_hash,
                nickname=req.nickname.strip(),
                role=req.role,
                register_source="admin_assigned",
                email_provider=analysis.provider,
                email_trust_score=analysis.trust_score,
                is_active=True,
                created_by=creator_admin_id,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return AccountItem(
                id=user.id,
                username=user.username,
                email=user.email,
                canonical_email=user.canonical_email,
                nickname=user.nickname,
                role=user.role,
                register_source=user.register_source,
                email_provider=user.email_provider,
                email_trust_score=user.email_trust_score,
                is_active=user.is_active,
                online_sessions=0,
                created_by=user.created_by,
                last_login_at=user.last_login_at,
                created_at=user.created_at,
            )
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("MySQL admin_create_account failed: %s", exc)
        if not (settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH):
            raise BusinessException(
                "数据库暂不可用，无法分配用户",
                code=50301,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        _ensure_dev_fallback_seed()
        for item in _dev_fallback_users.values():
            if (
                item["email"] == analysis.email
                or item["canonical_email"] == analysis.canonical_email
                or (username and item["username"] == username)
            ):
                raise BusinessException(
                    "邮箱或用户名已存在",
                    code=40901,
                    status_code=status.HTTP_409_CONFLICT,
                ) from exc

        uid = next_dev_fallback_user_id()
        record = {
            "id": uid,
            "username": username,
            "email": analysis.email,
            "canonical_email": analysis.canonical_email,
            "password_hash": pwd_hash,
            "nickname": req.nickname.strip(),
            "role": req.role,
            "register_source": "admin_assigned",
            "email_provider": analysis.provider,
            "email_trust_score": analysis.trust_score,
            "is_active": True,
            "online_sessions": 0,
            "created_by": creator_admin_id,
            "last_login_at": None,
            "created_at": now,
        }
        _dev_fallback_users[uid] = record
        return AccountItem(**{k: v for k, v in record.items() if k != "password_hash"})


async def admin_update_account_role(
    user_id: int,
    role_code: str,
    *,
    operator_id: int,
    operator_role: str,
) -> dict[str, Any]:
    """变更指定账号的 RBAC 角色，并强制下线其全部旧会话以使新权限立即生效。"""
    clean_role = role_code.strip()
    if user_id == operator_id:
        raise BusinessException("不能修改当前登录管理员自身的角色", code=40069)

    role_meta = await rbac_service.get_role_meta(clean_role)
    if not role_meta.get("is_enabled"):
        raise BusinessException(f"目标角色「{clean_role}」不存在或已禁用", code=40068)
    if clean_role == "super_admin" and operator_role != "super_admin":
        raise BusinessException("仅超级管理员有权授予超级管理员角色", code=40301, status_code=403)

    settings = get_settings()
    try:
        factory = get_session_factory()
        async with factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise BusinessException(
                    "目标用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                )
            if user.role == "super_admin" and operator_role != "super_admin":
                raise BusinessException(
                    "无权降级或修改超级管理员账号角色", code=40301, status_code=403
                )
            if user.role == "super_admin" and clean_role != "super_admin":
                sup_cnt = (
                    await session.scalar(
                        select(func.count(User.id)).where(
                            User.role == "super_admin", User.is_active.is_(True)
                        )
                    )
                    or 0
                )
                if sup_cnt <= 1:
                    raise BusinessException("至少须保留一位活跃超级管理员，不可降级", code=40070)

            user.role = clean_role
            await session.commit()
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        if settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH:
            store = get_dev_fallback_users()
            item = store.get(user_id)
            if item is None:
                raise BusinessException(
                    "目标用户不存在", code=40401, status_code=status.HTTP_404_NOT_FOUND
                ) from exc
            if item["role"] == "super_admin" and operator_role != "super_admin":
                raise BusinessException(
                    "无权降级或修改超级管理员账号角色", code=40301, status_code=403
                ) from exc
            if item["role"] == "super_admin" and clean_role != "super_admin":
                sup_cnt = sum(
                    1
                    for u in store.values()
                    if u.get("role") == "super_admin" and u.get("is_active")
                )
                if sup_cnt <= 1:
                    raise BusinessException(
                        "至少须保留一位活跃超级管理员，不可降级", code=40070
                    ) from exc
            item["role"] = clean_role
        else:
            raise BusinessException(
                "数据库暂不可用", code=50301, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
            ) from exc

    kicked = await session_service.revoke_all_sessions(user_id)
    return {
        "id": user_id,
        "role": clean_role,
        "role_name": role_meta.get("name", clean_role),
        "kicked_sessions": kicked,
    }
