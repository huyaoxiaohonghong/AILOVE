from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import yaml
from fastapi import status
from sqlalchemy import delete, desc, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import BusinessException
from app.core.permissions import has_permission
from app.db.mysql import get_session_factory
from app.models.knowledge_base import KBRawSource, KBSkill, KBWikiBase, KBWikiPage
from app.services.kb_file_parser import BundleFileEntry, extract_wikilinks, slugify_text
from app.services.rbac_service import get_role_meta

logger = logging.getLogger(__name__)
_BEIJING_TZ = timezone(timedelta(hours=8))

# 内存降级存储（全局唯一单例，无 MySQL 的单测或离线开发环境下保持全功能一致）
_mem_kbs: dict[int, dict[str, Any]] = {}
_mem_sources: dict[int, dict[str, Any]] = {}
_mem_pages: dict[int, dict[str, Any]] = {}
_mem_skills: dict[int, dict[str, Any]] = {}
_mem_seq = {"kb": 1, "source": 1, "page": 1, "skill": 1}

_STOPWORDS = frozenset(
    {
        "怎么",
        "什么",
        "如何",
        "为什么",
        "可以",
        "请问",
        "一下",
        "关于",
        "我们",
        "你们",
        "这个",
        "那个",
        "一个",
        "没有",
        "需要",
        "进行",
        "如果",
        "以及",
        "但是",
        "因为",
        "所以",
        "知识库",
        "skill",
        "wiki",
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "what",
        "how",
    }
)
_SKILL_CMD_RE = re.compile(r"/skill:([a-zA-Z0-9_-]{2,64})")


def _now_utc_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _now_bj_str() -> str:
    return datetime.now(_BEIJING_TZ).strftime("%Y-%m-%d %H:%M")


def _safe_json_loads(raw: str, default: Any) -> Any:
    try:
        parsed = json.loads(raw or "")
        return parsed if parsed is not None else default
    except (json.JSONDecodeError, TypeError):
        return default


def _extract_summary_line(text: str, max_len: int = 160) -> str:
    cleaned = re.sub(
        r"^\ufeff?---\s*\n.*?\n---\s*(?:\n|$)",
        "",
        text or "",
        count=1,
        flags=re.DOTALL,
    ).strip()
    m_h1 = re.match(r"^#\s+[^\n]*\n+(.+)$", cleaned, re.DOTALL)
    if m_h1 and m_h1.group(1).strip():
        cleaned = m_h1.group(1)
    flat = re.sub(r"\s+", " ", re.sub(r"[#>*`\[\]]", "", cleaned)).strip()
    return flat[:max_len] + ("…" if len(flat) > max_len else "")


def _kb_row_to_dict(row: KBWikiBase) -> dict[str, Any]:
    return {
        "id": int(row.id),
        "slug": row.slug,
        "name": row.name,
        "description": row.description or "",
        "category": row.category or "general",
        "owner_scope": row.owner_scope,
        "visibility": row.visibility or "private",
        "schema_md": row.schema_md or "",
        "index_md": row.index_md or "",
        "log_md": row.log_md or "",
        "source_count": int(row.source_count or 0),
        "page_count": int(row.page_count or 0),
        "last_lint_score": row.last_lint_score,
        "last_lint_report": _safe_json_loads(row.last_lint_json, None),
        "last_compiled_at": row.last_compiled_at.isoformat() if row.last_compiled_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _source_row_to_dict(row: KBRawSource, *, include_text: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": int(row.id),
        "kb_id": int(row.kb_id),
        "filename": row.filename,
        "rel_path": row.rel_path or row.filename,
        "mime_type": row.mime_type or "text/plain",
        "file_size": int(row.file_size or 0),
        "content_sha256": row.content_sha256,
        "char_count": len(row.raw_text or ""),
        "ingest_status": row.ingest_status or "pending",
        "ingest_error": row.ingest_error or "",
        "ingested_at": row.ingested_at.isoformat() if row.ingested_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if include_text:
        data["raw_text"] = row.raw_text or ""
    return data


def _page_row_to_dict(row: KBWikiPage, *, include_content: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": int(row.id),
        "kb_id": int(row.kb_id),
        "page_path": row.page_path,
        "slug": row.slug,
        "title": row.title,
        "page_type": row.page_type or "concept",
        "summary": row.summary or "",
        "links": _safe_json_loads(row.links_json, []),
        "source_ids": _safe_json_loads(row.source_ids_json, []),
        "version": int(row.version or 1),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if include_content:
        data["content_md"] = row.content_md or ""
    return data


def _skill_row_to_dict(row: KBSkill, *, kb_name: str = "") -> dict[str, Any]:
    return {
        "id": int(row.id),
        "kb_id": int(row.kb_id),
        "kb_name": kb_name,
        "slug": row.slug,
        "name": row.name,
        "description": row.description or "",
        "triggers": _safe_json_loads(row.triggers_json, []),
        "skill_md": row.skill_md or "",
        "version": row.version or "1.0.0",
        "owner_scope": row.owner_scope,
        "visibility": row.visibility or "private",
        "is_enabled": bool(row.is_enabled),
        "usage_count": int(row.usage_count or 0),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def build_default_schema_md(name: str, description: str = "") -> str:
    return (
        f"# {name} · LLM Wiki Schema\n\n"
        f"> 领域说明：{description or '基于 LLM Wiki 架构增量编排的个人与团队知识库'}\n\n"
        "## 1. 三层目录约定\n"
        "- `raw/`：不可变原始资料层（Markdown / PDF / DOCX / TXT 等），AI 仅读取与引用，绝不改写。\n"
        "- `wiki/`：LLM 编译维护的互链知识层，按 `summaries/`、`concepts/`、`entities/`、`insights/` 组织。\n"
        "- `index.md`：全库知识地图与每页一句话摘要（检索时优先浏览此目录）。\n"
        "- `log.md`：只增不删的时间线操作日志（ingest / query-insight / lint / publish-skill）。\n\n"
        "## 2. 编译与引用规范\n"
        "- 每个词条使用 `[[词条标题]]` 或 `[[slug]]` 建立双向概念互链。\n"
        "- 回答用户问题时，沿 `index.md` → 命中词条 → 1 跳 `[[wikilinks]]` 收集要点并自然内化为专业建议，"
        "不在回复正文中输出 `[词条标题]` 或暴露内部目录结构。\n"
        "- 若知识库未覆盖某个细节，如实说明缺失范围，严禁编造。\n"
    )


def build_index_md(kb_name: str, pages: list[dict[str, Any]]) -> str:
    sections: dict[str, tuple[str, list[dict[str, Any]]]] = {
        "overview": ("总览导航 (Overview)", []),
        "summary": ("原始资料精要 (Summaries)", []),
        "concept": ("核心概念与方法 (Concepts)", []),
        "entity": ("人物与实体档案 (Entities)", []),
        "insight": ("问答沉淀洞察 (Insights)", []),
    }
    for p in pages:
        ptype = str(p.get("page_type") or "concept")
        if ptype not in sections:
            ptype = "concept"
        sections[ptype][1].append(p)

    lines = [
        f"# {kb_name} · 知识索引 (index.md)",
        "",
        f"> 更新时间：{_now_bj_str()} (北京时间) · 共 {len(pages)} 篇 Wiki 词条",
        "",
    ]
    for _, (label, items) in sections.items():
        if not items:
            continue
        lines.append(f"## {label}")
        for item in sorted(items, key=lambda x: str(x.get("title") or "")):
            summary = str(item.get("summary") or "").strip() or "暂无摘要"
            lines.append(f"- [[{item['title']}]] (`{item['page_path']}`) — {summary}")
        lines.append("")
    if len(pages) == 0:
        lines.append("- （暂无词条，请先上传 `raw/` 原始资料并点击编译入库）")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _append_log(current_log: str, op: str, detail: str) -> str:
    header = ""
    if not current_log.strip():
        header = "# LLM Wiki Operation Log\n\n"
    entry = f"## [{_now_bj_str()}] {op} | {detail}\n"
    return header + (current_log.rstrip() + "\n" if current_log.strip() else "") + entry


def build_default_skill_md(
    *,
    name: str,
    slug: str,
    description: str,
    kb_slug: str,
    triggers: list[str],
    version: str,
    index_md: str,
    pages: list[dict[str, Any]],
) -> str:
    fm = yaml.safe_dump(
        {
            "name": name,
            "slug": slug,
            "description": description or f"调用「{name}」LLM Wiki 知识库精准回答相关问题",
            "version": version,
            "kb_slug": kb_slug,
            "triggers": triggers,
        },
        allow_unicode=True,
        sort_keys=False,
    ).strip()

    preview_lines = [f"- [[{p['title']}]]：{p.get('summary') or ''}" for p in pages[:18]]
    catalog_block = (
        "\n".join(preview_lines)
        if preview_lines
        else "- （当前词条为空，调用时将回退检索 raw/ 原始资料）"
    )
    trigger_text = (
        "、".join(triggers)
        if triggers
        else f"（未设自动触发词，可通过对话选择或 /skill:{slug} 显式调用）"
    )
    index_excerpt = "\n".join((index_md or "").splitlines()[:24])

    return (
        f"---\n{fm}\n---\n\n"
        f"# {name} · 知识库 Skill\n\n"
        f"> 适用场景：{description or '围绕本知识库沉淀的方法论、案例与资料进行有据可查的问答与推理'}\n\n"
        f"## 触发条件\n"
        f"- 显式指令：`/skill:{slug}` 或在对话工具栏勾选本 Skill\n"
        f"- 自动触发关键词：{trigger_text}\n\n"
        f"## 检索与无痕回答协议\n"
        f"1. 结合命中的 `wiki/` 互链词条与关联上下文，将专业要点自然内化为贴合用户处境的回答。\n"
        f"2. 请直接用自然对话口吻输出建议，不要在正文中输出 `[词条标题]` 等方括号引用标签，也不要提及“知识库/词条”等内部结构字眼。\n"
        f"3. 若当前资料未涵盖用户追问的某个具体细节，保持诚实克制，切勿臆测编造。\n\n"
        f"## 核心词条地图 ({len(pages)} 篇)\n"
        f"{catalog_block}\n\n"
        f"## index.md 概览\n"
        f"```markdown\n{index_excerpt}\n```\n"
    )


# ---------------------------------------------------------------------------
# Repository Layer (MySQL with seamless in-memory fallback)
# ---------------------------------------------------------------------------


async def _repo_next_unique_slug(model_cls: Any, desired: str) -> str:
    base = slugify_text(desired, fallback="kb", max_len=52)
    existing_slugs: set[str] = set()
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(select(model_cls.slug).where(model_cls.slug.like(f"{base}%")))
            ).scalars().all()
            existing_slugs = {str(r) for r in rows}
    except (SQLAlchemyError, OSError):
        pool = _mem_skills if model_cls is KBSkill else _mem_kbs
        existing_slugs = {str(item["slug"]) for item in pool.values()}

    if base not in existing_slugs:
        return base
    for idx in range(2, 100):
        candidate = f"{base[:46]}-{idx}"
        if candidate not in existing_slugs:
            return candidate
    return f"{base[:44]}-{hashlib.sha1(str(datetime.now(UTC).timestamp()).encode()).hexdigest()[:6]}"


async def _repo_list_kbs() -> list[dict[str, Any]]:
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(select(KBWikiBase).order_by(desc(KBWikiBase.id)))
            ).scalars().all()
            return [_kb_row_to_dict(r) for r in rows]
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("KB list fallback to mem: %s", exc)
        return sorted((dict(v) for v in _mem_kbs.values()), key=lambda x: x["id"], reverse=True)


async def _repo_get_kb(kb_id: int) -> dict[str, Any] | None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBWikiBase).where(KBWikiBase.id == kb_id))
            ).scalar_one_or_none()
            return _kb_row_to_dict(row) if row else None
    except (SQLAlchemyError, OSError):
        item = _mem_kbs.get(int(kb_id))
        return dict(item) if item else None


async def _repo_get_kb_by_slug(slug: str) -> dict[str, Any] | None:
    clean_slug = (slug or "").strip()
    if not clean_slug:
        return None
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBWikiBase).where(KBWikiBase.slug == clean_slug))
            ).scalar_one_or_none()
            return _kb_row_to_dict(row) if row else None
    except (SQLAlchemyError, OSError):
        for item in _mem_kbs.values():
            if item.get("slug") == clean_slug:
                return dict(item)
        return None


async def _repo_get_kbs_by_ids(kb_ids: list[int]) -> dict[int, dict[str, Any]]:
    clean_ids = list(dict.fromkeys(int(i) for i in kb_ids))
    if not clean_ids:
        return {}
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(select(KBWikiBase).where(KBWikiBase.id.in_(clean_ids)))
            ).scalars().all()
            return {int(r.id): _kb_row_to_dict(r) for r in rows}
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("KB batch lookup fallback to mem: %s", exc)
        return {kid: dict(_mem_kbs[kid]) for kid in clean_ids if kid in _mem_kbs}


async def _repo_create_kb(fields: dict[str, Any]) -> dict[str, Any]:
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = KBWikiBase(
                slug=fields["slug"],
                name=fields["name"],
                description=fields.get("description", ""),
                category=fields.get("category", "general"),
                owner_scope=fields["owner_scope"],
                visibility=fields.get("visibility", "private"),
                schema_md=fields.get("schema_md", ""),
                index_md=fields.get("index_md", ""),
                log_md=fields.get("log_md", ""),
                source_count=0,
                page_count=0,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _kb_row_to_dict(row)
    except (SQLAlchemyError, OSError):
        kid = _mem_seq["kb"]
        _mem_seq["kb"] += 1
        rec = {
            "id": kid,
            "slug": fields["slug"],
            "name": fields["name"],
            "description": fields.get("description", ""),
            "category": fields.get("category", "general"),
            "owner_scope": fields["owner_scope"],
            "visibility": fields.get("visibility", "private"),
            "schema_md": fields.get("schema_md", ""),
            "index_md": fields.get("index_md", ""),
            "log_md": fields.get("log_md", ""),
            "source_count": 0,
            "page_count": 0,
            "last_lint_score": None,
            "last_lint_report": None,
            "last_compiled_at": None,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        _mem_kbs[kid] = rec
        return dict(rec)


async def _repo_update_kb(kb_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBWikiBase).where(KBWikiBase.id == kb_id))
            ).scalar_one_or_none()
            if row is None:
                return None
            for k, v in patch.items():
                if k == "last_lint_report":
                    row.last_lint_json = json.dumps(v, ensure_ascii=False) if v is not None else ""
                elif hasattr(row, k):
                    setattr(row, k, v)
            row.updated_at = now
            await session.commit()
            await session.refresh(row)
            return _kb_row_to_dict(row)
    except (SQLAlchemyError, OSError):
        rec = _mem_kbs.get(int(kb_id))
        if rec is None:
            return None
        for k, v in patch.items():
            if k == "last_compiled_at" and isinstance(v, datetime):
                rec[k] = v.isoformat()
            else:
                rec[k] = v
        rec["updated_at"] = now.isoformat()
        return dict(rec)


async def _repo_delete_kb(kb_id: int) -> bool:
    try:
        factory = get_session_factory()
        async with factory() as session:
            res = await session.execute(delete(KBWikiBase).where(KBWikiBase.id == kb_id))
            await session.commit()
            return int(res.rowcount or 0) > 0
    except (SQLAlchemyError, OSError):
        removed = _mem_kbs.pop(int(kb_id), None) is not None
        if removed:
            for sid in [k for k, v in _mem_sources.items() if v["kb_id"] == kb_id]:
                _mem_sources.pop(sid, None)
            for pid in [k for k, v in _mem_pages.items() if v["kb_id"] == kb_id]:
                _mem_pages.pop(pid, None)
            for skid in [k for k, v in _mem_skills.items() if v["kb_id"] == kb_id]:
                _mem_skills.pop(skid, None)
        return removed


async def _repo_list_sources(kb_id: int, *, include_text: bool = True) -> list[dict[str, Any]]:
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(
                    select(KBRawSource).where(KBRawSource.kb_id == kb_id).order_by(KBRawSource.id)
                )
            ).scalars().all()
            return [_source_row_to_dict(r, include_text=include_text) for r in rows]
    except (SQLAlchemyError, OSError):
        items = [dict(v) for v in _mem_sources.values() if v["kb_id"] == kb_id]
        items.sort(key=lambda x: x["id"])
        if not include_text:
            for item in items:
                item.pop("raw_text", None)
        return items


async def _repo_upsert_source(
    kb_id: int, entry: BundleFileEntry, *, status_val: str = "pending"
) -> tuple[dict[str, Any], bool]:
    """按 content_sha256 去重写入 raw/ 资料，返回 (source_dict, deduplicated)。"""
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            existing = (
                await session.execute(
                    select(KBRawSource).where(
                        KBRawSource.kb_id == kb_id,
                        KBRawSource.content_sha256 == entry.sha256,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return _source_row_to_dict(existing), True
            row = KBRawSource(
                kb_id=kb_id,
                filename=entry.filename[:255],
                rel_path=(entry.rel_path or entry.filename)[:255],
                mime_type=entry.mime_type[:100],
                file_size=len(entry.raw_bytes),
                content_sha256=entry.sha256,
                raw_text=entry.text,
                ingest_status=status_val,
                ingested_at=now if status_val == "ingested" else None,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _source_row_to_dict(row), False
    except (SQLAlchemyError, OSError):
        for v in _mem_sources.values():
            if v["kb_id"] == kb_id and v["content_sha256"] == entry.sha256:
                return dict(v), True
        sid = _mem_seq["source"]
        _mem_seq["source"] += 1
        rec = {
            "id": sid,
            "kb_id": kb_id,
            "filename": entry.filename[:255],
            "rel_path": (entry.rel_path or entry.filename)[:255],
            "mime_type": entry.mime_type[:100],
            "file_size": len(entry.raw_bytes),
            "content_sha256": entry.sha256,
            "char_count": len(entry.text),
            "raw_text": entry.text,
            "ingest_status": status_val,
            "ingest_error": "",
            "ingested_at": now.isoformat() if status_val == "ingested" else None,
            "created_at": now.isoformat(),
        }
        _mem_sources[sid] = rec
        return dict(rec), False


async def _repo_update_source_status(source_id: int, ingest_status: str, ingest_error: str = "") -> None:
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(
                update(KBRawSource)
                .where(KBRawSource.id == source_id)
                .values(
                    ingest_status=ingest_status,
                    ingest_error=ingest_error[:500],
                    ingested_at=now if ingest_status == "ingested" else None,
                )
            )
            await session.commit()
    except (SQLAlchemyError, OSError):
        rec = _mem_sources.get(int(source_id))
        if rec is not None:
            rec["ingest_status"] = ingest_status
            rec["ingest_error"] = ingest_error[:500]
            rec["ingested_at"] = now.isoformat() if ingest_status == "ingested" else None


async def _repo_delete_source(kb_id: int, source_id: int) -> bool:
    try:
        factory = get_session_factory()
        async with factory() as session:
            res = await session.execute(
                delete(KBRawSource).where(KBRawSource.kb_id == kb_id, KBRawSource.id == source_id)
            )
            await session.commit()
            return int(res.rowcount or 0) > 0
    except (SQLAlchemyError, OSError):
        rec = _mem_sources.get(int(source_id))
        if rec and rec["kb_id"] == kb_id:
            _mem_sources.pop(int(source_id), None)
            return True
        return False


async def _repo_list_pages(kb_id: int, *, include_content: bool = True) -> list[dict[str, Any]]:
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(
                    select(KBWikiPage).where(KBWikiPage.kb_id == kb_id).order_by(KBWikiPage.id)
                )
            ).scalars().all()
            return [_page_row_to_dict(r, include_content=include_content) for r in rows]
    except (SQLAlchemyError, OSError):
        items = [dict(v) for v in _mem_pages.values() if v["kb_id"] == kb_id]
        items.sort(key=lambda x: x["id"])
        if not include_content:
            for item in items:
                item.pop("content_md", None)
        return items


async def _repo_get_page(kb_id: int, page_id: int) -> dict[str, Any] | None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(
                    select(KBWikiPage).where(KBWikiPage.kb_id == kb_id, KBWikiPage.id == page_id)
                )
            ).scalar_one_or_none()
            return _page_row_to_dict(row) if row else None
    except (SQLAlchemyError, OSError):
        rec = _mem_pages.get(int(page_id))
        return dict(rec) if rec and rec["kb_id"] == kb_id else None


async def _repo_upsert_page(
    kb_id: int,
    *,
    page_path: str,
    slug: str,
    title: str,
    page_type: str,
    summary: str,
    content_md: str,
    source_ids: list[int],
) -> dict[str, Any]:
    now = _now_utc_naive()
    links = extract_wikilinks(content_md)
    try:
        factory = get_session_factory()
        async with factory() as session:
            existing = (
                await session.execute(
                    select(KBWikiPage).where(
                        KBWikiPage.kb_id == kb_id,
                        KBWikiPage.page_path == page_path,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                row = KBWikiPage(
                    kb_id=kb_id,
                    page_path=page_path[:255],
                    slug=slug[:128],
                    title=title[:200],
                    page_type=page_type[:24],
                    summary=summary[:500],
                    content_md=content_md,
                    links_json=json.dumps(links, ensure_ascii=False),
                    source_ids_json=json.dumps(source_ids),
                    version=1,
                )
                session.add(row)
                await session.commit()
                await session.refresh(row)
                return _page_row_to_dict(row)

            merged_sids = sorted(set(_safe_json_loads(existing.source_ids_json, [])) | set(source_ids))
            existing.slug = slug[:128]
            existing.title = title[:200]
            existing.page_type = page_type[:24]
            existing.summary = summary[:500]
            existing.content_md = content_md
            existing.links_json = json.dumps(links, ensure_ascii=False)
            existing.source_ids_json = json.dumps(merged_sids)
            existing.version = int(existing.version or 1) + 1
            existing.updated_at = now
            await session.commit()
            await session.refresh(existing)
            return _page_row_to_dict(existing)
    except (SQLAlchemyError, OSError):
        for rec in _mem_pages.values():
            if rec["kb_id"] == kb_id and rec["page_path"] == page_path:
                rec["slug"] = slug[:128]
                rec["title"] = title[:200]
                rec["page_type"] = page_type[:24]
                rec["summary"] = summary[:500]
                rec["content_md"] = content_md
                rec["links"] = links
                rec["source_ids"] = sorted(set(rec.get("source_ids") or []) | set(source_ids))
                rec["version"] = int(rec.get("version") or 1) + 1
                rec["updated_at"] = now.isoformat()
                return dict(rec)
        pid = _mem_seq["page"]
        _mem_seq["page"] += 1
        rec = {
            "id": pid,
            "kb_id": kb_id,
            "page_path": page_path[:255],
            "slug": slug[:128],
            "title": title[:200],
            "page_type": page_type[:24],
            "summary": summary[:500],
            "content_md": content_md,
            "links": links,
            "source_ids": source_ids,
            "version": 1,
            "updated_at": now.isoformat(),
        }
        _mem_pages[pid] = rec
        return dict(rec)


async def _repo_delete_page(kb_id: int, page_id: int) -> bool:
    try:
        factory = get_session_factory()
        async with factory() as session:
            res = await session.execute(
                delete(KBWikiPage).where(KBWikiPage.kb_id == kb_id, KBWikiPage.id == page_id)
            )
            await session.commit()
            return int(res.rowcount or 0) > 0
    except (SQLAlchemyError, OSError):
        rec = _mem_pages.get(int(page_id))
        if rec and rec["kb_id"] == kb_id:
            _mem_pages.pop(int(page_id), None)
            return True
        return False


async def _repo_get_skill_by_kb(kb_id: int) -> dict[str, Any] | None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBSkill).where(KBSkill.kb_id == kb_id))
            ).scalar_one_or_none()
            return _skill_row_to_dict(row) if row else None
    except (SQLAlchemyError, OSError):
        for sk in _mem_skills.values():
            if sk["kb_id"] == kb_id:
                return dict(sk)
        return None


async def _repo_get_skill(skill_id: int) -> dict[str, Any] | None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBSkill).where(KBSkill.id == skill_id))
            ).scalar_one_or_none()
            if row is None:
                return None
            kb = (
                await session.execute(select(KBWikiBase.name).where(KBWikiBase.id == row.kb_id))
            ).scalar_one_or_none()
            return _skill_row_to_dict(row, kb_name=str(kb or ""))
    except (SQLAlchemyError, OSError):
        sk = _mem_skills.get(int(skill_id))
        if not sk:
            return None
        out = dict(sk)
        kb = _mem_kbs.get(int(sk["kb_id"]))
        out["kb_name"] = kb["name"] if kb else ""
        return out


async def _repo_list_skills() -> list[dict[str, Any]]:
    try:
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(select(KBSkill).order_by(desc(KBSkill.usage_count), desc(KBSkill.id)))
            ).scalars().all()
            kb_rows = (await session.execute(select(KBWikiBase.id, KBWikiBase.name))).all()
            kb_names = {int(r[0]): str(r[1]) for r in kb_rows}
            return [_skill_row_to_dict(r, kb_name=kb_names.get(int(r.kb_id), "")) for r in rows]
    except (SQLAlchemyError, OSError):
        out: list[dict[str, Any]] = []
        for sk in _mem_skills.values():
            rec = dict(sk)
            kb = _mem_kbs.get(int(sk["kb_id"]))
            rec["kb_name"] = kb["name"] if kb else ""
            out.append(rec)
        out.sort(key=lambda x: (-int(x.get("usage_count") or 0), -int(x["id"])))
        return out


async def _repo_upsert_skill(kb_id: int, fields: dict[str, Any]) -> dict[str, Any]:
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBSkill).where(KBSkill.kb_id == kb_id))
            ).scalar_one_or_none()
            if row is None:
                row = KBSkill(
                    kb_id=kb_id,
                    slug=fields["slug"],
                    name=fields["name"],
                    description=fields.get("description", ""),
                    triggers_json=json.dumps(fields.get("triggers") or [], ensure_ascii=False),
                    skill_md=fields["skill_md"],
                    version=fields.get("version", "1.0.0"),
                    owner_scope=fields["owner_scope"],
                    visibility=fields.get("visibility", "private"),
                    is_enabled=bool(fields.get("is_enabled", True)),
                    usage_count=0,
                )
                session.add(row)
            else:
                row.name = fields.get("name", row.name)
                row.description = fields.get("description", row.description)
                row.triggers_json = json.dumps(fields.get("triggers") or [], ensure_ascii=False)
                row.skill_md = fields.get("skill_md", row.skill_md)
                row.version = fields.get("version", row.version)
                row.visibility = fields.get("visibility", row.visibility)
                row.is_enabled = bool(fields.get("is_enabled", row.is_enabled))
                row.updated_at = now
            await session.commit()
            await session.refresh(row)
            return _skill_row_to_dict(row)
    except (SQLAlchemyError, OSError):
        for sk in _mem_skills.values():
            if sk["kb_id"] == kb_id:
                sk.update(
                    {
                        "name": fields.get("name", sk["name"]),
                        "description": fields.get("description", sk["description"]),
                        "triggers": list(fields.get("triggers") or []),
                        "skill_md": fields.get("skill_md", sk["skill_md"]),
                        "version": fields.get("version", sk["version"]),
                        "visibility": fields.get("visibility", sk["visibility"]),
                        "is_enabled": bool(fields.get("is_enabled", sk["is_enabled"])),
                        "updated_at": now.isoformat(),
                    }
                )
                return dict(sk)
        sid = _mem_seq["skill"]
        _mem_seq["skill"] += 1
        rec = {
            "id": sid,
            "kb_id": kb_id,
            "slug": fields["slug"],
            "name": fields["name"],
            "description": fields.get("description", ""),
            "triggers": list(fields.get("triggers") or []),
            "skill_md": fields["skill_md"],
            "version": fields.get("version", "1.0.0"),
            "owner_scope": fields["owner_scope"],
            "visibility": fields.get("visibility", "private"),
            "is_enabled": bool(fields.get("is_enabled", True)),
            "usage_count": 0,
            "updated_at": now.isoformat(),
        }
        _mem_skills[sid] = rec
        return dict(rec)


async def _repo_update_skill(skill_id: int, patch: dict[str, Any]) -> dict[str, Any] | None:
    now = _now_utc_naive()
    try:
        factory = get_session_factory()
        async with factory() as session:
            row = (
                await session.execute(select(KBSkill).where(KBSkill.id == skill_id))
            ).scalar_one_or_none()
            if row is None:
                return None
            for k, v in patch.items():
                if k == "triggers":
                    row.triggers_json = json.dumps(v or [], ensure_ascii=False)
                elif hasattr(row, k):
                    setattr(row, k, v)
            row.updated_at = now
            await session.commit()
            await session.refresh(row)
            return _skill_row_to_dict(row)
    except (SQLAlchemyError, OSError):
        sk = _mem_skills.get(int(skill_id))
        if sk is None:
            return None
        sk.update(patch)
        sk["updated_at"] = now.isoformat()
        return dict(sk)


async def _repo_inc_skill_usage(skill_id: int) -> None:
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(
                update(KBSkill)
                .where(KBSkill.id == skill_id)
                .values(usage_count=KBSkill.usage_count + 1)
            )
            await session.commit()
    except (SQLAlchemyError, OSError):
        sk = _mem_skills.get(int(skill_id))
        if sk is not None:
            sk["usage_count"] = int(sk.get("usage_count") or 0) + 1


# ---------------------------------------------------------------------------
# Access Control & Shared Store Operations
# ---------------------------------------------------------------------------


async def _role_permissions(role: str) -> list[str]:
    if not role:
        return []
    try:
        meta = await get_role_meta(role)
        return list(meta.get("permissions") or [])
    except Exception as exc:
        logger.debug("Role permission lookup fallback for %s: %s", role, exc)
        return []


async def _ensure_can_publish_public(role: str) -> None:
    """校验当前角色是否具备发布全平台公开知识库/Skill 的管理权限（防止普通用户跨租户投毒公开 Skill）。"""
    perms = await _role_permissions(role)
    if not has_permission(perms, "kb:manage"):
        raise BusinessException(
            "仅拥有平台知识库管理权限的管理员可创建或发布公开知识库与 Skill",
            code=40311,
            status_code=status.HTTP_403_FORBIDDEN,
        )


async def _can_manage_kb(kb: dict[str, Any], owner_scope: str, role: str) -> bool:
    if kb["owner_scope"] == owner_scope:
        return True
    perms = await _role_permissions(role)
    return has_permission(perms, "kb:manage")


async def _can_read_kb(kb: dict[str, Any], owner_scope: str, role: str) -> bool:
    if kb.get("visibility") == "public":
        return True
    if kb["owner_scope"] == owner_scope:
        return True
    perms = await _role_permissions(role)
    return has_permission(perms, "kb:view") or has_permission(perms, "kb:manage")


async def _require_kb(kb_id: int, *, owner_scope: str, role: str, write: bool = False) -> dict[str, Any]:
    kb = await _repo_get_kb(kb_id)
    if kb is None:
        raise BusinessException("目标知识库不存在", code=40410, status_code=404)
    allowed = (
        await _can_manage_kb(kb, owner_scope, role)
        if write
        else await _can_read_kb(kb, owner_scope, role)
    )
    if not allowed:
        raise BusinessException(
            "无权操作或访问该私有知识库",
            code=40310,
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return kb


async def _create_kb_record(
    *,
    name: str,
    slug: str = "",
    description: str = "",
    category: str = "general",
    visibility: str = "private",
    schema_md: str = "",
    owner_scope: str,
    role: str = "user",
) -> dict[str, Any]:
    if visibility == "public":
        await _ensure_can_publish_public(role)
    clean_name = name.strip()[:100]
    if not clean_name:
        raise BusinessException("知识库名称不能为空", code=40075)
    resolved_slug = await _repo_next_unique_slug(KBWikiBase, slug.strip() or clean_name)
    resolved_schema = schema_md.strip() or build_default_schema_md(clean_name, description)
    initial_index = build_index_md(clean_name, [])
    initial_log = _append_log("", "create", f"初始化知识库「{clean_name}」 (slug={resolved_slug})")
    return await _repo_create_kb(
        {
            "slug": resolved_slug,
            "name": clean_name,
            "description": description.strip()[:500],
            "category": (category or "general").strip()[:32],
            "owner_scope": owner_scope,
            "visibility": "public" if visibility == "public" else "private",
            "schema_md": resolved_schema,
            "index_md": initial_index,
            "log_md": initial_log,
        }
    )


async def _get_kb_detail_record(kb_id: int, *, owner_scope: str, role: str) -> dict[str, Any]:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=False)
    sources = await _repo_list_sources(kb_id, include_text=False)
    pages = await _repo_list_pages(kb_id, include_content=False)
    skill = await _repo_get_skill_by_kb(kb_id)
    can_manage = await _can_manage_kb(kb, owner_scope, role)
    return {
        "kb": kb,
        "can_manage": can_manage,
        "sources": sources,
        "pages": pages,
        "skill": skill,
    }


async def _publish_skill_record(
    kb_id: int,
    *,
    owner_scope: str,
    role: str,
    name: str = "",
    slug: str = "",
    description: str = "",
    triggers: list[str] | None = None,
    skill_md: str = "",
    version: str = "1.0.0",
    visibility: str | None = None,
    is_enabled: bool = True,
) -> dict[str, Any]:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    pages = await _repo_list_pages(kb_id, include_content=False)
    existing = await _repo_get_skill_by_kb(kb_id)

    skill_name = (name or (existing["name"] if existing else "") or kb["name"]).strip()[:100]
    raw_desc = description or (existing["description"] if existing else "") or kb.get("description") or ""
    skill_desc = raw_desc.strip()[:500]
    if existing and not slug.strip():
        skill_slug = existing["slug"]
    else:
        skill_slug = await _repo_next_unique_slug(KBSkill, slug.strip() or kb["slug"] or skill_name)

    if triggers is not None and len(triggers) > 0:
        clean_triggers = [t.strip() for t in triggers if t.strip()][:30]
    elif existing and existing.get("triggers"):
        clean_triggers = existing["triggers"]
    else:
        auto_trigs = [skill_name]
        for p in pages[:6]:
            if p["page_type"] != "overview" and len(p["title"]) <= 20:
                auto_trigs.append(p["title"])
        clean_triggers = list(dict.fromkeys(auto_trigs))[:12]

    final_md = skill_md.strip()
    if not final_md:
        final_md = build_default_skill_md(
            name=skill_name,
            slug=skill_slug,
            description=skill_desc,
            kb_slug=kb["slug"],
            triggers=clean_triggers,
            version=version or "1.0.0",
            index_md=kb.get("index_md") or "",
            pages=pages,
        )

    final_vis = visibility if visibility in {"private", "public"} else kb["visibility"]
    if final_vis == "public":
        await _ensure_can_publish_public(role)
    saved = await _repo_upsert_skill(
        kb_id,
        {
            "slug": skill_slug,
            "name": skill_name,
            "description": skill_desc,
            "triggers": clean_triggers,
            "skill_md": final_md,
            "version": (version or "1.0.0")[:32],
            "owner_scope": kb["owner_scope"],
            "visibility": final_vis,
            "is_enabled": is_enabled,
        },
    )
    saved["kb_name"] = kb["name"]

    next_log = _append_log(
        kb.get("log_md") or "",
        "publish-skill",
        f"发布/更新 Skill「{skill_name}」(/skill:{skill_slug}, v{saved['version']})",
    )
    await _repo_update_kb(kb_id, {"log_md": next_log})
    return saved
