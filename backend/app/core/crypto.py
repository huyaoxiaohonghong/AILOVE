from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


def _derive_fernet(secret_key: str, salt_prefix: bytes) -> Fernet:
    digest = hashlib.sha256(salt_prefix + secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


@lru_cache(maxsize=4)
def _build_multi_fernet(data_key: str, jwt_key: str) -> MultiFernet:
    """按密钥缓存 MultiFernet 实例：支持独立 DATA_ENCRYPTION_KEY 轮换并兼容历史 JWT_SECRET_KEY 密文。"""
    clean_data = (data_key or "").strip()
    clean_jwt = jwt_key or ""
    legacy_fernet = _derive_fernet(clean_jwt, b"ailove-ai-key-v1:")
    if clean_data and clean_data != clean_jwt:
        primary_fernet = _derive_fernet(clean_data, b"ailove-data-key-v2:")
        return MultiFernet([primary_fernet, legacy_fernet])
    return MultiFernet([legacy_fernet])


def _get_fernet() -> MultiFernet:
    """基于独立数据加密密钥（或历史回退 JWT 密钥）派生 Fernet 实例，用于安全落库敏感凭据。"""
    cfg = get_settings()
    return _build_multi_fernet(cfg.DATA_ENCRYPTION_KEY, cfg.JWT_SECRET_KEY)


def encrypt_secret(plain_text: str) -> str:
    clean = (plain_text or "").strip()
    if not clean:
        return ""
    return _get_fernet().encrypt(clean.encode("utf-8")).decode("ascii")


def decrypt_secret(cipher_text: str) -> str:
    clean = (cipher_text or "").strip()
    if not clean:
        return ""
    try:
        return _get_fernet().decrypt(clean.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # 兼容尚未加密的旧值或异常密文，避免崩溃
        return ""


def mask_api_key(plain_key: str) -> str:
    """将 API Key 脱敏展示，例如 sk-1234****abcd。"""
    key = (plain_key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:6]}****{key[-4:]}"
