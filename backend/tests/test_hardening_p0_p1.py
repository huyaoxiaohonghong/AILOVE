from __future__ import annotations

import io
import json
import zipfile

import pytest

from app.core.config import get_settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.exceptions import BusinessException
from app.core.network import validate_outbound_url
from app.main import _audit_security_settings
from app.services import kb_file_parser
from app.services.audit_log_service import serialize_summary
from app.services.kb_file_parser import parse_bundle_zip


def test_audit_summary_redacts_incognito_and_intimate_fields():
    incognito_raw = json.dumps(
        {
            "message": "我很焦虑，昨晚整夜没睡",
            "incognito": True,
            "session_id": "sess_123",
        }
    ).encode("utf-8")
    incognito_summary = json.loads(serialize_summary(incognito_raw))
    assert incognito_summary == {"incognito": True, "summary": "***INCOGNITO_REDACTED***"}

    normal_raw = json.dumps(
        {
            "message": "TA 回我嗯嗯怎么破冰",
            "partner_message": "嗯嗯",
            "draft_message": "你什么态度",
            "images": ["data:image/png;base64,AAAA"],
            "background_notes": "异地恋两年",
            "scene": "cold_reply",
        }
    ).encode("utf-8")
    summary = json.loads(serialize_summary(normal_raw))
    assert summary["message"] == "***PRIVATE***"
    assert summary["partner_message"] == "***PRIVATE***"
    assert summary["draft_message"] == "***PRIVATE***"
    assert summary["images"] == "***PRIVATE_LIST(1)***"
    assert summary["background_notes"] == "***PRIVATE***"
    assert summary["scene"] == "cold_reply"


def test_validate_outbound_url_ssrf_guard():
    for bad_url in (
        "http://127.0.0.1:8000",
        "http://169.254.169.254/latest/meta-data",
        "http://mysql:3306",
        "http://[::ffff:127.0.0.1]/v1",
        "http://service.internal/api",
        "http://10.0.0.8:11434/v1",
    ):
        with pytest.raises(BusinessException):
            validate_outbound_url(bad_url, field_label="测试地址", allow_private=False)

    assert validate_outbound_url("https://api.deepseek.com", allow_private=False) == "https://api.deepseek.com"
    assert (
        validate_outbound_url("http://127.0.0.1:11434/v1", allow_private=True)
        == "http://127.0.0.1:11434/v1"
    )


def test_multi_fernet_data_encryption_key_rotation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "legacy-jwt-secret-key-at-least-32-chars")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    try:
        legacy_cipher = encrypt_secret("sk-legacy-secret-8899")
        assert decrypt_secret(legacy_cipher) == "sk-legacy-secret-8899"

        # 启用独立 DATA_ENCRYPTION_KEY 后，新密文可解密，且历史 JWT 密文依然平滑兼容解密
        monkeypatch.setenv("DATA_ENCRYPTION_KEY", "dedicated-data-key-rotation-32-chars!!")
        get_settings.cache_clear()
        new_cipher = encrypt_secret("sk-rotated-secret-1122")
        assert decrypt_secret(new_cipher) == "sk-rotated-secret-1122"
        assert decrypt_secret(legacy_cipher) == "sk-legacy-secret-8899"
    finally:
        get_settings.cache_clear()


def test_parse_bundle_zip_blocks_streaming_bomb(monkeypatch: pytest.MonkeyPatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("raw/big.md", "A" * 50_000)

    raw_bytes = buf.getvalue()

    # 1. 验证流式按块读取的硬截断保护（即使直接读取内部条目也不会把大文件读入内存）
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        with pytest.raises(BusinessException, match="超出 30 MB 限制"):
            kb_file_parser._read_zip_entry_bounded(
                zf,
                "raw/big.md",
                4096,
                "压缩包解压总大小超出 30 MB 限制",
            )

    # 2. 验证整包解析上限与伪造篡改头（CRC/file_size 不一致）均转换为可控 BusinessException
    monkeypatch.setattr(kb_file_parser, "MAX_UNCOMPRESSED_BYTES", 4096)
    with pytest.raises(BusinessException, match="超出 30 MB 限制"):
        parse_bundle_zip(raw_bytes)

    orig_infolist = zipfile.ZipFile.infolist

    def fake_infolist(self: zipfile.ZipFile):
        items = orig_infolist(self)
        for item in items:
            item.file_size = 10
        return items

    monkeypatch.setattr(zipfile.ZipFile, "infolist", fake_infolist)
    with pytest.raises(BusinessException, match="损坏|无效"):
        parse_bundle_zip(raw_bytes)


def test_audit_security_settings_fail_fast_in_production(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "dev-only-secret-key-please-change-in-production")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
            _audit_security_settings()

        monkeypatch.setenv("JWT_SECRET_KEY", "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6-strong!")
        get_settings.cache_clear()
        _audit_security_settings()
    finally:
        get_settings.cache_clear()
