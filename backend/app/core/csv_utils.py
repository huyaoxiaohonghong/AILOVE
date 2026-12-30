from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from typing import Any

from fastapi.responses import Response

from app.core.network import build_content_disposition

# 防止 Excel / LibreOffice / WPS CSV 公式注入攻击（OWASP CSV Injection，含前导空白/换行绕过防护）
_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "|")
_DANGEROUS_STRIPPED_PREFIXES = ("=", "+", "-", "@", "|")


def sanitize_csv_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip()
    if text[0] in _DANGEROUS_PREFIXES or (stripped and stripped[0] in _DANGEROUS_STRIPPED_PREFIXES):
        return "'" + text
    return text


def render_csv_bytes(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> bytes:
    """生成带 UTF-8 BOM 的防公式注入 CSV 字节流（Excel 打开中文零乱码）。"""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_csv_response(
    *,
    filename: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> Response:
    safe_name = "".join(c for c in filename if c.isalnum() or c in {"-", "_", "."}) or "export.csv"
    if not safe_name.endswith(".csv"):
        safe_name += ".csv"
    payload = render_csv_bytes(headers, rows)
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": build_content_disposition(safe_name, fallback="export.csv"),
            "Cache-Control": "no-store",
        },
    )
