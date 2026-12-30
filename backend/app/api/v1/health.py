from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import bearer_scheme
from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.mysql import check_mysql_health
from app.db.redis import check_redis_health
from app.schemas.common import ok
from app.services.ai_config_service import resolve_runtime_config
from app.services.rbac_service import get_role_meta
from app.services.session_service import session_service

router = APIRouter(tags=["系统健康"])


async def _is_authenticated_admin_probe(
    credentials: HTTPAuthorizationCredentials | None,
) -> bool:
    """判断健康探测请求是否携带了有效的后台管理端会话凭证。"""
    if credentials is None or not credentials.credentials:
        return False
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception:
        return False
    if payload.get("type") not in {"admin", "user"}:
        return False
    jti = str(payload.get("jti", ""))
    if await session_service.validate_and_touch_session(jti) is None:
        return False
    role_meta = await get_role_meta(str(payload.get("role") or ""))
    return bool(role_meta.get("is_enabled") and role_meta.get("is_admin_portal"))


@router.get("/health", summary="系统与依赖健康检查")
async def health_check(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    settings = get_settings()
    mysql_ok, mysql_status = await check_mysql_health()
    redis_ok, redis_status = await check_redis_health()
    ai_cfg = await resolve_runtime_config()
    is_admin = await _is_authenticated_admin_probe(credentials)

    public_mysql_status = "connected" if mysql_ok else "disconnected"
    public_redis_status = "connected" if redis_ok else "disconnected"

    langchain_info: dict[str, object] = {
        "configured": ai_cfg.is_configured,
        "provider": ai_cfg.provider,
        "protocol": ai_cfg.protocol,
        "model": ai_cfg.model_name,
        "base_url": ai_cfg.base_url if is_admin else "",
    }
    if is_admin:
        langchain_info["config_name"] = ai_cfg.name
        langchain_info["last_test_status"] = ai_cfg.last_test_status
        langchain_info["last_test_latency_ms"] = ai_cfg.last_test_latency_ms

    return ok(
        {
            "status": "ok" if (mysql_ok and redis_ok) else "degraded",
            "app": settings.APP_NAME,
            "env": settings.APP_ENV if is_admin else "",
            "timestamp": datetime.now(UTC).isoformat(),
            "services": {
                "mysql": {
                    "healthy": mysql_ok,
                    "status": mysql_status if is_admin else public_mysql_status,
                },
                "redis": {
                    "healthy": redis_ok,
                    "status": redis_status if is_admin else public_redis_status,
                },
                "langchain": langchain_info,
                "wechat": {
                    "configured": settings.is_wechat_configured,
                },
            },
        }
    )
