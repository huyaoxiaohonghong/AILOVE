from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import BusinessException
from app.core.security import hash_password, verify_password
from app.db.mysql import get_session_factory
from app.models.admin_user import AdminUser
from app.models.user import User
from app.schemas.auth import AuthTokenResponse, EmailRegisterRequest, SendEmailCodeRequest, UserProfile
from app.services import email_service, rbac_service, sys_config_service
from app.services.auth_account_service import (
    admin_create_account,
    admin_update_account_role,
    change_own_password,
    get_fresh_user_profile,
    reset_password_by_email,
    update_own_profile,
)
from app.services.auth_store import (
    _consume_captcha_or_raise,
    _dev_fallback_users,
    _ensure_dev_fallback_seed,
    _enrich_profile_rbac,
    _find_user_by_email,
    _issue_web_token,
    _to_user_profile,
    get_dev_fallback_users,
    next_dev_fallback_user_id,
    validate_password_strength,
)
from app.services.auth_wechat_service import _exchange_wx_code, login_wechat_user
from app.services.email_validator import email_trust_analyzer
from app.services.session_service import login_rate_limiter, record_login_log

logger = logging.getLogger(__name__)
_DUMMY_PASSWORD_HASH = hash_password("ailove-timing-guard-dummy-2026")

__all__ = [
    "_consume_captcha_or_raise",
    "_dev_fallback_users",
    "_ensure_dev_fallback_seed",
    "_enrich_profile_rbac",
    "_exchange_wx_code",
    "_find_user_by_email",
    "_issue_web_token",
    "_to_user_profile",
    "admin_create_account",
    "admin_update_account_role",
    "change_own_password",
    "ensure_default_admin",
    "get_dev_fallback_users",
    "get_fresh_user_profile",
    "login_account",
    "login_wechat_user",
    "register_user_by_email",
    "reset_password_by_email",
    "send_auth_email_code",
    "update_own_profile",
    "validate_password_strength",
]


async def ensure_default_admin() -> None:
    """若 MySQL 可用且尚未初始化默认管理员，则自动创建（同步写入 users 与 admin_users）。"""
    settings = get_settings()
    pwd_hash = hash_password(settings.DEFAULT_ADMIN_PASSWORD)

    try:
        factory = get_session_factory()
        async with factory() as session:
            existing_user = (
                await session.execute(
                    select(User).where(User.username == settings.DEFAULT_ADMIN_USERNAME)
                )
            ).scalar_one_or_none()
            if existing_user is None:
                session.add(
                    User(
                        username=settings.DEFAULT_ADMIN_USERNAME,
                        email="admin@ailove.local",
                        canonical_email="admin@ailove.local",
                        password_hash=pwd_hash,
                        nickname="系统管理员",
                        role="super_admin",
                        register_source="system_bootstrap",
                        email_provider="系统内置账号",
                        email_trust_score=100,
                        is_active=True,
                    )
                )

            existing_legacy = (
                await session.execute(
                    select(AdminUser).where(AdminUser.username == settings.DEFAULT_ADMIN_USERNAME)
                )
            ).scalar_one_or_none()
            if existing_legacy is None:
                session.add(
                    AdminUser(
                        username=settings.DEFAULT_ADMIN_USERNAME,
                        password_hash=pwd_hash,
                        nickname="系统管理员",
                        role="super_admin",
                        is_active=True,
                    )
                )

            await session.commit()
            logger.info("Default admin bootstrap verified: %s", settings.DEFAULT_ADMIN_USERNAME)
    except IntegrityError:
        logger.info("Default admin account already initialized by another worker.")
    except Exception as exc:
        logger.warning("Skip default admin bootstrap (MySQL unavailable or not migrated): %s", exc)


async def send_auth_email_code(req: SendEmailCodeRequest) -> dict[str, Any]:
    """发送注册验证或重置密码用的 6 位一次性邮箱验证码。"""
    if req.scene == "register":
        if await sys_config_service.get_bool("site.maintenance_mode", default=False):
            raise BusinessException(
                "系统当前正在维护中，暂不开放新用户注册",
                code=50305,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if not await sys_config_service.get_bool("registration.enabled", default=True):
            raise BusinessException(
                "管理员已关闭邮箱自助注册，请联系管理员分配账号",
                code=40305,
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if not await sys_config_service.get_bool("registration.email_verify_required", default=False):
            raise BusinessException(
                "当前未开启注册邮箱验证码校验，可直接提交注册",
                code=40027,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    if await sys_config_service.get_bool("registration.slider_captcha_enabled", default=True):
        await _consume_captcha_or_raise(req.captcha_token, scene=req.scene)

    if req.scene == "register":
        strict_email = await sys_config_service.get_bool(
            "registration.strict_email_policy", default=True
        )
        analysis = await email_trust_analyzer.analyze(
            req.email, check_mx=True, strict_registration=strict_email
        )
        if not analysis.allowed:
            raise BusinessException(analysis.summary, code=40020)

        existing = await _find_user_by_email(analysis.email, analysis.canonical_email)
        if existing is not None:
            raise BusinessException(
                "该邮箱已注册（含同邮箱别名），请直接登录或找回密码",
                code=40901,
                status_code=status.HTTP_409_CONFLICT,
            )
        return await email_service.issue_and_send_code(
            to_email=analysis.email,
            canonical_email=analysis.canonical_email,
            scene="register",
        )

    analysis = await email_trust_analyzer.analyze(
        req.email, check_mx=False, strict_registration=False
    )
    if analysis.category in {"invalid_syntax", "homograph_attack"}:
        raise BusinessException(analysis.summary, code=40020)

    user_rec = await _find_user_by_email(analysis.email, analysis.canonical_email)
    if user_rec is None:
        raise BusinessException(
            "该邮箱尚未注册账号，请确认后重试",
            code=40401,
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not user_rec["is_active"]:
        raise BusinessException(
            "该账号已被禁用，请联系管理员处理",
            code=40302,
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if str(user_rec["email"]).lower().endswith(".local"):
        raise BusinessException(
            "系统内置演示邮箱不支持邮件找回密码，请联系管理员重置",
            code=40020,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return await email_service.issue_and_send_code(
        to_email=user_rec["email"],
        canonical_email=analysis.canonical_email,
        scene="reset_password",
    )


async def register_user_by_email(
    req: EmailRegisterRequest,
    *,
    client_ip: str = "",
    user_agent: str = "",
) -> AuthTokenResponse:
    """用户邮箱自助注册：结合系统动态策略校验滑动验证 / 邮箱验证码 + 正规邮箱算法 + 归一化防重。"""
    settings = get_settings()

    if await sys_config_service.get_bool("site.maintenance_mode", default=False):
        raise BusinessException(
            "系统当前正在维护中，暂不开放新用户注册",
            code=50305,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if not await sys_config_service.get_bool("registration.enabled", default=True):
        raise BusinessException(
            "管理员已关闭邮箱自助注册，请联系管理员分配账号",
            code=40305,
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if await sys_config_service.get_bool("registration.invite_code_required", default=False):
        from app.services import invite_code_service  # noqa: PLC0415

        await invite_code_service.verify_invite_code_only(req.invite_code)

    email_verify_required = await sys_config_service.get_bool(
        "registration.email_verify_required", default=False
    )
    if not email_verify_required:
        if await sys_config_service.get_bool("registration.slider_captcha_enabled", default=True):
            await _consume_captcha_or_raise(req.captcha_token, scene="register")

    strict_email = await sys_config_service.get_bool(
        "registration.strict_email_policy", default=True
    )
    analysis = await email_trust_analyzer.analyze(
        req.email, check_mx=True, strict_registration=strict_email
    )
    if not analysis.allowed:
        raise BusinessException(
            analysis.summary,
            code=40020,
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    min_pwd_len = await sys_config_service.get_int("security.password_min_length", default=8)
    validate_password_strength(req.password, min_length=min_pwd_len)

    nickname = (req.nickname or "").strip() or analysis.email.split("@", 1)[0][:32]
    pwd_hash = hash_password(req.password)
    now = datetime.now(UTC).replace(tzinfo=None)

    try:
        factory = get_session_factory()
        async with factory() as session:
            existing = (
                await session.execute(
                    select(User).where(
                        or_(
                            User.email == analysis.email,
                            User.canonical_email == analysis.canonical_email,
                        )
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise BusinessException(
                    "该邮箱已注册（含同邮箱别名），请直接登录",
                    code=40901,
                    status_code=status.HTTP_409_CONFLICT,
                )

            if email_verify_required:
                await email_service.verify_and_consume_code(
                    canonical_email=analysis.canonical_email,
                    scene="register",
                    submitted_code=req.email_code,
                )

            if await sys_config_service.get_bool("registration.invite_code_required", default=False):
                from app.services import invite_code_service  # noqa: PLC0415

                await invite_code_service.verify_and_consume_invite_code(req.invite_code)

            user = User(
                username=None,
                email=analysis.email,
                canonical_email=analysis.canonical_email,
                password_hash=pwd_hash,
                nickname=nickname,
                role="user",
                register_source="email_register",
                email_provider=analysis.provider,
                email_trust_score=analysis.trust_score,
                is_active=True,
                last_login_at=now,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            profile = _to_user_profile(user, auth_mode="mysql")
            await record_login_log(
                user_id=user.id,
                account=user.email,
                ip=client_ip,
                user_agent=user_agent,
                status="success",
            )
            return await _issue_web_token(
                profile, client_ip=client_ip, user_agent=user_agent
            )
    except BusinessException:
        raise
    except IntegrityError as exc:
        raise BusinessException(
            "该邮箱已被注册，请直接登录",
            code=40901,
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("MySQL register failed: %s", exc)
        if not (settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH):
            raise BusinessException(
                "数据库服务暂不可用，请联系管理员",
                code=50301,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        _ensure_dev_fallback_seed()
        for item in _dev_fallback_users.values():
            if (
                item["email"] == analysis.email
                or item["canonical_email"] == analysis.canonical_email
            ):
                raise BusinessException(
                    "该邮箱已注册（含同邮箱别名），请直接登录",
                    code=40901,
                    status_code=status.HTTP_409_CONFLICT,
                ) from exc

        if email_verify_required:
            await email_service.verify_and_consume_code(
                canonical_email=analysis.canonical_email,
                scene="register",
                submitted_code=req.email_code,
            )

        if await sys_config_service.get_bool("registration.invite_code_required", default=False):
            from app.services import invite_code_service  # noqa: PLC0415

            await invite_code_service.verify_and_consume_invite_code(req.invite_code)

        uid = next_dev_fallback_user_id()
        _dev_fallback_users[uid] = {
            "id": uid,
            "username": None,
            "email": analysis.email,
            "canonical_email": analysis.canonical_email,
            "password_hash": pwd_hash,
            "nickname": nickname,
            "role": "user",
            "register_source": "email_register",
            "email_provider": analysis.provider,
            "email_trust_score": analysis.trust_score,
            "is_active": True,
            "created_by": None,
            "last_login_at": now,
            "created_at": now,
        }
        profile = UserProfile(
            id=uid,
            username=None,
            email=analysis.email,
            nickname=nickname,
            role="user",
            register_source="email_register",
            email_provider=analysis.provider,
            email_trust_score=analysis.trust_score,
            auth_mode="dev-fallback",
        )
        await record_login_log(
            user_id=uid,
            account=analysis.email,
            ip=client_ip,
            user_agent=user_agent,
            status="success",
        )
        return await _issue_web_token(profile, client_ip=client_ip, user_agent=user_agent)


async def login_account(
    account: str,
    password: str,
    captcha_token: str,
    *,
    require_admin: bool = False,
    client_ip: str = "",
    user_agent: str = "",
) -> AuthTokenResponse:
    """统一账号登录：防爆破锁定 + 滑动验证 + 24小时多点会话 + 登录安全审计。"""
    settings = get_settings()
    acct = account.strip()
    acct_lower = acct.lower()

    # 1. 归一化账号标识与登录防爆破锁定检查（阻断 Gmail 点号/+号别名及双键轮换绕过）
    canonical_lookup = acct_lower
    if "@" in acct_lower:
        local, domain = acct_lower.split("@", 1)
        clean_local = local.split("+", 1)[0]
        if domain in {"gmail.com", "googlemail.com"}:
            canonical_lookup = f"{clean_local.replace('.', '')}@gmail.com"
        else:
            canonical_lookup = f"{clean_local}@{domain}"

    for lock_probe in dict.fromkeys((acct_lower, canonical_lookup)):
        locked, retry_secs = await login_rate_limiter.check_locked(lock_probe)
        if locked:
            mins = max(1, (retry_secs + 59) // 60)
            raise BusinessException(
                f"密码连续输错次数过多，账号已临时锁定，请约 {mins} 分钟后再试",
                code=42901,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    # 2. 滑动验证一次性票据校验（受系统配置动态控制）
    if await sys_config_service.get_bool("registration.slider_captcha_enabled", default=True):
        await _consume_captcha_or_raise(captcha_token, scene="login")

    async def _ensure_uid_not_locked(target_uid: int) -> None:
        uid_locked, uid_retry = await login_rate_limiter.check_locked(f"uid:{target_uid}")
        if uid_locked:
            mins = max(1, (uid_retry + 59) // 60)
            raise BusinessException(
                f"密码连续输错次数过多，账号已临时锁定，请约 {mins} 分钟后再试",
                code=42901,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    async def _clear_all_lock_keys(target_uid: int, email_val: str, username_val: str | None) -> None:
        keys = {acct_lower, canonical_lookup, f"uid:{target_uid}"}
        if email_val:
            keys.add(email_val.strip().lower())
        if username_val:
            keys.add(username_val.strip().lower())
        for k in keys:
            if k:
                await login_rate_limiter.clear_failures(k)

    async def _handle_wrong_password(target_uid: int | None) -> None:
        bucket_key = f"uid:{target_uid}" if target_uid is not None else canonical_lookup
        fail_count, just_locked, remain = await login_rate_limiter.record_failure(bucket_key)
        if bucket_key != canonical_lookup:
            await login_rate_limiter.record_failure(canonical_lookup)
        reason = "触发防爆破锁定" if just_locked else "账号或密码错误"
        await record_login_log(
            user_id=target_uid,
            account=acct,
            ip=client_ip,
            user_agent=user_agent,
            status="failed",
            fail_reason=reason,
        )
        if just_locked:
            from app.services import alert_service  # noqa: PLC0415

            lock_mins = await sys_config_service.get_int(
                "security.login_lock_minutes", default=settings.LOGIN_LOCK_MINUTES
            )
            alert_service.schedule_login_lockout_alert(
                account=acct,
                client_ip=client_ip,
                fail_count=fail_count,
                lock_minutes=lock_mins,
            )
            raise BusinessException(
                f"密码连续错误达到上限，账号已锁定 {lock_mins} 分钟",
                code=42901,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        raise BusinessException(
            f"账号或密码错误（还剩 {remain} 次尝试机会）",
            code=40101,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    async def _validate_role_access(role_code: str, target_uid: int) -> None:
        role_meta = await rbac_service.get_role_meta(role_code)
        if not role_meta.get("is_enabled"):
            await record_login_log(
                user_id=target_uid,
                account=acct,
                ip=client_ip,
                user_agent=user_agent,
                status="failed",
                fail_reason=f"所属角色 {role_code} 已禁用",
            )
            raise BusinessException(
                "所属账号角色已被禁用，请联系管理员",
                code=40301,
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if require_admin and not role_meta.get("is_admin_portal"):
            raise BusinessException(
                "该账号无管理后台访问权限",
                code=40300,
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if await sys_config_service.get_bool("site.maintenance_mode", default=False):
            if not role_meta.get("is_admin_portal"):
                raise BusinessException(
                    "系统正在维护中，暂仅限管理角色登录",
                    code=50305,
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

    try:
        factory = get_session_factory()
        async with factory() as session:
            user = (
                await session.execute(
                    select(User).where(
                        or_(
                            User.username == acct,
                            User.email == acct_lower,
                            User.canonical_email == canonical_lookup,
                        )
                    )
                )
            ).scalar_one_or_none()
            if user is None:
                # 恒定执行一次 bcrypt 计算，消除不存在账号的毫秒级时序枚举侧信道
                verify_password(password, _DUMMY_PASSWORD_HASH)
                await _handle_wrong_password(None)
                raise AssertionError("unreachable")

            await _ensure_uid_not_locked(int(user.id))
            if not verify_password(password, user.password_hash):
                await _handle_wrong_password(int(user.id))
                raise AssertionError("unreachable")

            if not user.is_active:
                await record_login_log(
                    user_id=user.id,
                    account=acct,
                    ip=client_ip,
                    user_agent=user_agent,
                    status="failed",
                    fail_reason="账号已被管理员禁用",
                )
                raise BusinessException(
                    "该账号已被管理员禁用，请联系管理员",
                    code=40301,
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            await _validate_role_access(user.role, user.id)

            await _clear_all_lock_keys(int(user.id), user.email, user.username)
            user.last_login_at = datetime.now(UTC).replace(tzinfo=None)
            await session.commit()
            await record_login_log(
                user_id=user.id,
                account=acct,
                ip=client_ip,
                user_agent=user_agent,
                status="success",
            )
            return await _issue_web_token(
                _to_user_profile(user, auth_mode="mysql"),
                client_ip=client_ip,
                user_agent=user_agent,
            )
    except BusinessException:
        raise
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("MySQL login query failed: %s", exc)
        if not (settings.is_development and settings.ALLOW_DEV_FALLBACK_AUTH):
            raise BusinessException(
                "数据库服务暂不可用，请联系管理员",
                code=50301,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        _ensure_dev_fallback_seed()
        matched: dict[str, Any] | None = None
        for item in _dev_fallback_users.values():
            if (
                item["username"] == acct
                or item["email"] == acct_lower
                or item["canonical_email"] == canonical_lookup
            ):
                matched = item
                break

        if matched is None:
            verify_password(password, _DUMMY_PASSWORD_HASH)
            await _handle_wrong_password(None)
            raise AssertionError("unreachable") from exc
        await _ensure_uid_not_locked(int(matched["id"]))
        if not verify_password(password, matched["password_hash"]):
            await _handle_wrong_password(int(matched["id"]))
            raise AssertionError("unreachable") from exc
        if not matched["is_active"]:
            await record_login_log(
                user_id=matched["id"],
                account=acct,
                ip=client_ip,
                user_agent=user_agent,
                status="failed",
                fail_reason="账号已被管理员禁用",
            )
            raise BusinessException(
                "该账号已被管理员禁用",
                code=40301,
                status_code=status.HTTP_403_FORBIDDEN,
            ) from exc
        await _validate_role_access(matched["role"], matched["id"])

        await _clear_all_lock_keys(int(matched["id"]), matched["email"], matched.get("username"))
        matched["last_login_at"] = datetime.now(UTC).replace(tzinfo=None)
        profile = UserProfile(
            id=matched["id"],
            username=matched["username"],
            email=matched["email"],
            nickname=matched["nickname"],
            role=matched["role"],
            register_source=matched["register_source"],
            email_provider=matched["email_provider"],
            email_trust_score=matched["email_trust_score"],
            auth_mode="dev-fallback",
        )
        await record_login_log(
            user_id=matched["id"],
            account=acct,
            ip=client_ip,
            user_agent=user_agent,
            status="success",
        )
        return await _issue_web_token(profile, client_ip=client_ip, user_agent=user_agent)
