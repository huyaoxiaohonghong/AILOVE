from __future__ import annotations

import asyncio
import io
import json
import posixpath
import re
import zipfile
from typing import Any

from app.core.exceptions import BusinessException
from app.services.kb_compiler import _refresh_kb_index_and_overview, compile_sources_into_wiki
from app.services.kb_file_parser import (
    BundleFileEntry,
    classify_bundle_files,
    parse_bundle_zip,
    parse_skill_md_frontmatter,
    slugify_text,
)
from app.services.kb_store import (
    _create_kb_record,
    _extract_summary_line,
    _get_kb_detail_record,
    _now_bj_str,
    _publish_skill_record,
    _repo_get_skill_by_kb,
    _repo_list_pages,
    _repo_list_sources,
    _repo_update_kb,
    _repo_upsert_page,
    _repo_upsert_source,
    _require_kb,
    build_default_schema_md,
    build_default_skill_md,
    build_index_md,
)


async def export_skill_zip(kb_id: int, *, owner_scope: str, role: str) -> tuple[str, bytes]:
    """将整个知识库（SKILL.md + SCHEMA.md + index.md + log.md + wiki/ + raw/ + manifest.json）打包为 .zip。"""
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=False)
    pages = await _repo_list_pages(kb_id, include_content=True)
    sources = await _repo_list_sources(kb_id, include_text=True)
    skill = await _repo_get_skill_by_kb(kb_id)

    skill_slug = skill["slug"] if skill else kb["slug"]
    skill_md = (
        skill["skill_md"]
        if skill and skill.get("skill_md")
        else build_default_skill_md(
            name=kb["name"],
            slug=skill_slug,
            description=kb.get("description") or "",
            kb_slug=kb["slug"],
            triggers=[],
            version="1.0.0",
            index_md=kb.get("index_md") or "",
            pages=pages,
        )
    )
    manifest = {
        "format": "ailove-llm-wiki-skill/v1",
        "exported_at": _now_bj_str(),
        "kb": {
            "slug": kb["slug"],
            "name": kb["name"],
            "description": kb.get("description") or "",
            "category": kb.get("category") or "general",
            "visibility": kb.get("visibility") or "private",
        },
        "skill": {
            "slug": skill_slug,
            "name": skill["name"] if skill else kb["name"],
            "version": skill["version"] if skill else "1.0.0",
            "triggers": skill.get("triggers", []) if skill else [],
        },
        "counts": {
            "raw_sources": len(sources),
            "wiki_pages": len(pages),
        },
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("SKILL.md", skill_md)
        schema_content = kb.get("schema_md") or build_default_schema_md(
            kb["name"], kb.get("description", "")
        )
        zf.writestr("SCHEMA.md", schema_content)
        zf.writestr("index.md", kb.get("index_md") or build_index_md(kb["name"], pages))
        zf.writestr("log.md", kb.get("log_md") or "")
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        for p in pages:
            path = p["page_path"].lstrip("/")
            if not path.startswith("wiki/"):
                path = f"wiki/{path}"
            zf.writestr(path, p.get("content_md") or "")

        used_raw_paths: set[str] = set()
        for s in sources:
            rel = (s.get("rel_path") or s["filename"]).lstrip("/")
            base_no_ext, ext = posixpath.splitext(rel)
            if ext.lower() in {".pdf", ".docx"}:
                rel = f"{base_no_ext}.extracted.md"
            raw_arc = f"raw/{rel}"
            if raw_arc in used_raw_paths:
                raw_arc = f"raw/{s['id']}_{posixpath.basename(rel)}"
            used_raw_paths.add(raw_arc)
            zf.writestr(raw_arc, s.get("raw_text") or "")

    return f"{skill_slug}-skill.zip", buf.getvalue()


async def import_skill_bundle(
    *,
    owner_scope: str,
    role: str,
    zip_bytes: bytes | None = None,
    file_entries: list[tuple[str, bytes]] | None = None,
    override_name: str = "",
    override_visibility: str = "private",
    auto_compile: bool = True,
    use_llm: bool = True,
) -> dict[str, Any]:
    """整包导入本地文件 + SKILL.md（支持 .zip 整包或目录多文件），自动建库编译并激活 Skill。"""
    if zip_bytes:
        parsed = await asyncio.to_thread(parse_bundle_zip, zip_bytes)
    elif file_entries:
        parsed = await asyncio.to_thread(classify_bundle_files, file_entries)
    else:
        raise BusinessException("请提供 .zip 整包或本地目录文件列表", code=40070)

    skill_md_raw = str(parsed.get("skill_md") or "").strip()
    fm, _ = parse_skill_md_frontmatter(skill_md_raw)
    manifest = parsed.get("manifest") or {}
    manifest_kb = manifest.get("kb") if isinstance(manifest.get("kb"), dict) else {}
    manifest_skill = manifest.get("skill") if isinstance(manifest.get("skill"), dict) else {}

    kb_name = (
        override_name.strip()
        or str(fm.get("name") or manifest_kb.get("name") or manifest_skill.get("name") or "").strip()
        or f"导入知识库 {_now_bj_str()}"
    )[:100]
    kb_desc = str(fm.get("description") or manifest_kb.get("description") or "").strip()[:500]
    desired_slug = str(fm.get("kb_slug") or fm.get("slug") or manifest_kb.get("slug") or kb_name)
    category = str(manifest_kb.get("category") or "general")[:32]
    vis = "public" if override_visibility == "public" else "private"

    kb = await _create_kb_record(
        name=kb_name,
        slug=desired_slug,
        description=kb_desc,
        category=category,
        visibility=vis,
        schema_md=str(parsed.get("schema_md") or ""),
        owner_scope=owner_scope,
        role=role,
    )
    kb_id = int(kb["id"])

    raw_files: list[BundleFileEntry] = parsed.get("raw_files") or []
    wiki_files: list[dict[str, Any]] = parsed.get("wiki_files") or []
    has_prebuilt_wiki = len(wiki_files) > 0

    for rf in raw_files:
        await _repo_upsert_source(
            kb_id,
            rf,
            status_val="ingested" if has_prebuilt_wiki else "pending",
        )

    for wf in wiki_files:
        wpath = str(wf["page_path"])
        wtext = str(wf["text"])
        w_fm, w_body = parse_skill_md_frontmatter(wtext)
        fm_type = str(w_fm.get("type") or "").strip().lower()
        lower_path = wpath.lower()
        if fm_type in {"overview", "summary", "entity", "insight", "concept"}:
            ptype = fm_type
        elif "summaries/" in lower_path:
            ptype = "summary"
        elif "entities/" in lower_path:
            ptype = "entity"
        elif "insights/" in lower_path:
            ptype = "insight"
        elif lower_path.endswith("overview.md"):
            ptype = "overview"
        else:
            ptype = "concept"

        body_for_parse = w_body or wtext
        heading_match = re.search(r"^#\s+(.+)$", body_for_parse, re.MULTILINE)
        fallback_title = posixpath.splitext(wf["filename"])[0]
        wtitle = heading_match.group(1).strip()[:200] if heading_match else fallback_title
        wslug = slugify_text(posixpath.splitext(wf["filename"])[0], fallback="page")
        await _repo_upsert_page(
            kb_id,
            page_path=wpath,
            slug=wslug,
            title=wtitle,
            page_type=ptype,
            summary=_extract_summary_line(body_for_parse, 150),
            content_md=wtext,
            source_ids=[],
        )

    compile_res = None
    if not has_prebuilt_wiki and raw_files and auto_compile:
        compile_res = await compile_sources_into_wiki(
            kb_id,
            owner_scope=owner_scope,
            role=role,
            use_llm=use_llm,
        )
    else:
        existing_log = str(parsed.get("log_md") or kb.get("log_md") or "")
        await _repo_update_kb(kb_id, {"log_md": existing_log})
        kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=False)
        await _refresh_kb_index_and_overview(
            kb,
            log_op="import-bundle",
            log_detail=f"整包导入 {len(raw_files)} 份 raw/ 与 {len(wiki_files)} 篇 wiki/ 词条",
        )

    raw_trigs = (
        fm.get("triggers")
        if isinstance(fm.get("triggers"), list)
        else (manifest_skill.get("triggers") or [])
    )
    triggers = raw_trigs
    skill = await _publish_skill_record(
        kb_id,
        owner_scope=owner_scope,
        role=role,
        name=str(fm.get("name") or manifest_skill.get("name") or kb_name),
        slug=str(fm.get("slug") or manifest_skill.get("slug") or ""),
        description=kb_desc,
        triggers=[str(t) for t in triggers],
        skill_md=skill_md_raw,
        version=str(fm.get("version") or manifest_skill.get("version") or "1.0.0"),
        visibility=vis,
        is_enabled=True,
    )
    final_detail = await _get_kb_detail_record(kb_id, owner_scope=owner_scope, role=role)
    return {
        "kb": final_detail["kb"],
        "skill": skill,
        "imported_raw": len(raw_files),
        "imported_wiki": len(final_detail["pages"]),
        "compile_result": compile_res,
    }
