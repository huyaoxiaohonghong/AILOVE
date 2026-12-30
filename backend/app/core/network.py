from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import BusinessException

# 仅信任来自回环/内网/Docker 网桥等可信反向代理节点的转发头，防止公网直连伪造
_TRUSTED_PROXY_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")


def _normalize_ip(raw: str | None) -> str:
    """校验并规范化 IP 字符串；无效内容（如畸形头或注入字符）返回空串。"""
    if not raw:
        return ""
    candidate = raw.strip()
    if not candidate or len(candidate) > 64:
        return ""
    try:
        addr = ipaddress.ip_address(candidate)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return str(addr)
    except ValueError:
        return ""


def _is_trusted_proxy(peer_ip: str) -> bool:
    if not peer_ip:
        return False
    if peer_ip in {"testclient", "localhost"}:
        return True
    normalized = _normalize_ip(peer_ip)
    if not normalized:
        return False
    addr = ipaddress.ip_address(normalized)
    return any(addr in net for net in _TRUSTED_PROXY_NETWORKS)


def _resolve_ip(
    *,
    peer_ip: str,
    x_real_ip: str | None,
    x_forwarded_for: str | None,
    default: str,
) -> str:
    """按安全优先级解析客户端真实 IP。

    策略：
    1. 若直连对端（peer_ip）不属于内网/回环可信代理，直接拒绝信任任何代理头，返回 peer_ip；
    2. 开启 TRUST_X_FORWARDED_FOR=True（Nginx 外层另有可信 CDN/LB）时，
       优先取 X-Forwarded-For 最左有效 IP，其次 X-Real-IP；
    3. 默认 TRUST_X_FORWARDED_FOR=False（单层 Nginx 反代）时，
       忽略客户端可伪造的 X-Forwarded-For，仅信任由 Nginx 以 $remote_addr 覆写的 X-Real-IP；
    4. 最终回退到 TCP peer_ip 或调用方指定的 default。
    """
    if _is_trusted_proxy(peer_ip):
        if get_settings().TRUST_X_FORWARDED_FOR and x_forwarded_for:
            for part in x_forwarded_for.split(","):
                parsed = _normalize_ip(part)
                if parsed:
                    return parsed
        real_ip = _normalize_ip(x_real_ip)
        if real_ip:
            return real_ip

    normalized_peer = _normalize_ip(peer_ip)
    if normalized_peer:
        return normalized_peer
    return peer_ip or default


def extract_client_ip(request: Request, *, default: str = "unknown") -> str:
    """从 FastAPI Request 中安全提取客户端真实 IP（防 X-Forwarded-For 伪造）。"""
    peer_ip = request.client.host if request.client and request.client.host else ""
    return _resolve_ip(
        peer_ip=peer_ip,
        x_real_ip=request.headers.get("x-real-ip"),
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        default=default,
    )


def extract_client_ip_from_asgi(scope: dict[str, Any], *, default: str = "") -> str:
    """从纯 ASGI scope 中安全提取客户端真实 IP（供 AuditMiddleware 等中间件使用）。"""
    client = scope.get("client")
    peer_ip = str(client[0]) if client and len(client) > 0 and client[0] else ""

    x_real_ip = ""
    x_forwarded_for = ""
    raw_headers: Iterable[tuple[bytes, bytes]] = scope.get("headers", ())
    for k, v in raw_headers:
        kl = k.lower()
        if kl == b"x-real-ip" and not x_real_ip:
            x_real_ip = v.decode("latin1", errors="ignore")
        elif kl == b"x-forwarded-for" and not x_forwarded_for:
            x_forwarded_for = v.decode("latin1", errors="ignore")

    return _resolve_ip(
        peer_ip=peer_ip,
        x_real_ip=x_real_ip,
        x_forwarded_for=x_forwarded_for,
        default=default,
    )


_BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "metadata.google.internal"})
_BLOCKED_HOST_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home.arpa")
_SAFE_ASCII_FILENAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _is_non_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        ip_obj = ip_obj.ipv4_mapped
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK:
        return True
    return (
        ip_obj.is_loopback
        or ip_obj.is_private
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def _resolve_host_ips(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """解析域名对应的全部 A/AAAA IP，拦截指向内网/回环/元数据地址的公网域名（如 nip.io）。"""
    resolved: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return resolved
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        raw_ip = str(sockaddr[0]).split("%", 1)[0]
        try:
            resolved.append(ipaddress.ip_address(raw_ip))
        except ValueError:
            continue
    return resolved


def validate_outbound_host(
    raw_host: str,
    *,
    field_label: str = "目标主机",
    error_code: int = 40061,
    allow_private: bool = False,
    resolve_dns: bool = True,
) -> str:
    """校验出站主机名或 IP（用于 HTTP URL 与 SMTP 服务器等），阻断内网探测与 DNS 指向内网绕过。"""
    host = (raw_host or "").strip().lower().rstrip(".")
    if not host or any(ch.isspace() or ch in {"/", "\\", "@", ":"} for ch in host if "[" not in raw_host):
        # IPv6 字面量由 urlparse 提取后不含方括号，允许合法 IPv6 冒号
        if not host:
            raise BusinessException(f"{field_label} 缺少有效主机名", code=error_code)
        try:
            ipaddress.ip_address(host)
        except ValueError:
            raise BusinessException(f"{field_label} 主机名格式非法", code=error_code) from None

    if allow_private:
        return host

    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise BusinessException(f"不允许将 {field_label} 指向本机或内网域名", code=error_code)

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            raise BusinessException(
                f"不允许将 {field_label} 指向容器/内网短主机名", code=error_code
            ) from None
        if resolve_dns:
            for resolved_ip in _resolve_host_ips(host):
                if _is_non_public_ip(resolved_ip):
                    raise BusinessException(
                        f"不允许将 {field_label} 指向解析为内网或保留 IP 的域名",
                        code=error_code,
                    )
    else:
        if _is_non_public_ip(ip_obj):
            raise BusinessException(
                f"不允许将 {field_label} 指向内网、回环或保留 IP 地址", code=error_code
            )
    return host


def validate_outbound_url(
    url: str,
    *,
    field_label: str = "目标地址",
    error_code: int = 40061,
    allow_private: bool = False,
    resolve_dns: bool = True,
) -> str:
    """校验出站 URL 安全性，拦截内网、回环、元数据 IP、内嵌凭据与 DNS 指向内网域名（防 SSRF）。"""
    clean = (url or "").strip()
    if (
        not clean
        or any(c in clean for c in ("\r", "\n", "\x00"))
        or not (clean.startswith("https://") or clean.startswith("http://"))
    ):
        raise BusinessException(
            f"请填写有效的 http(s):// {field_label}",
            code=error_code,
        )
    parsed = urlparse(clean)
    if parsed.username is not None or parsed.password is not None:
        raise BusinessException(f"{field_label} 不允许在 URL 中内嵌账号或密码凭据", code=error_code)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise BusinessException(f"{field_label} 缺少有效主机名", code=error_code)

    validate_outbound_host(
        host,
        field_label=field_label,
        error_code=error_code,
        allow_private=allow_private,
        resolve_dns=resolve_dns,
    )
    return clean


def build_content_disposition(filename: str, *, fallback: str = "download.bin") -> str:
    """生成防响应头注入且兼容中文文件名的 RFC 5987 Content-Disposition 响应头。"""
    cleaned = (filename or "").replace("\r", "").replace("\n", "").replace('"', "").strip()
    if not cleaned:
        cleaned = fallback
    ascii_fallback = _SAFE_ASCII_FILENAME_RE.sub("_", cleaned).strip("._")
    ext = ""
    if "." in cleaned:
        raw_ext = cleaned.rsplit(".", 1)[-1]
        safe_ext = _SAFE_ASCII_FILENAME_RE.sub("", raw_ext)
        if safe_ext:
            ext = f".{safe_ext}"
    if not ascii_fallback:
        ascii_fallback = fallback
    elif ext and not ascii_fallback.lower().endswith(ext.lower()):
        ascii_fallback = f"{ascii_fallback}{ext}"

    if all(32 <= ord(ch) < 127 and ch not in {'"', ";", "\\"} for ch in cleaned):
        return f'attachment; filename="{cleaned}"'
    encoded = quote(cleaned, safe="")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"
