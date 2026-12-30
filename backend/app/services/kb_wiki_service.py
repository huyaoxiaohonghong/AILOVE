from __future__ import annotations

from typing import Any

from app.core.exceptions import BusinessException
from app.services.kb_builtin_seed import ensure_builtin_skills
from app.services.kb_bundle import export_skill_zip, import_skill_bundle
from app.services.kb_compiler import (
    _refresh_kb_index_and_overview,
    compile_sources_into_wiki,
    file_insight_to_wiki,
    lint_wiki,
)
from app.services.kb_file_parser import BundleFileEntry
from app.services.kb_retriever import (
    list_callable_skills,
    resolve_and_execute_skills,
    test_skill_query,
)
from app.services.kb_store import (
    _can_manage_kb,
    _can_read_kb,
    _create_kb_record,
    _ensure_can_publish_public,
    _get_kb_detail_record,
    _mem_kbs,
    _mem_pages,
    _mem_seq,
    _mem_skills,
    _mem_sources,
    _publish_skill_record,
    _repo_delete_kb,
    _repo_delete_page,
    _repo_delete_source,
    _repo_get_page,
    _repo_get_skill,
    _repo_get_skill_by_kb,
    _repo_list_kbs,
    _repo_list_skills,
    _repo_update_kb,
    _repo_update_skill,
    _repo_upsert_page,
    _repo_upsert_source,
    _require_kb,
    build_default_schema_md,
    build_default_skill_md,
    build_index_md,
)

__all__ = [
    "_mem_kbs",
    "_mem_pages",
    "_mem_seq",
    "_mem_skills",
    "_mem_sources",
    "build_default_schema_md",
    "build_default_skill_md",
    "build_index_md",
    "compile_sources_into_wiki",
    "create_kb",
    "delete_kb",
    "delete_source",
    "delete_wiki_page",
    "ensure_builtin_skills",
    "export_skill_zip",
    "file_insight_to_wiki",
    "get_kb_detail",
    "get_wiki_page",
    "import_skill_bundle",
    "lint_wiki",
    "list_callable_skills",
    "list_kbs",
    "publish_skill",
    "resolve_and_execute_skills",
    "test_skill_query",
    "update_kb",
    "update_skill",
    "update_wiki_page",
    "upload_sources",
]


async def list_kbs(*, owner_scope: str, role: str) -> list[dict[str, Any]]:
    all_kbs = await _repo_list_kbs()
    visible: list[dict[str, Any]] = []
    skills = await _repo_list_skills()
    skill_by_kb = {int(s["kb_id"]): s for s in skills}
    for kb in all_kbs:
        if await _can_read_kb(kb, owner_scope, role):
            item = dict(kb)
            item["is_owner"] = kb["owner_scope"] == owner_scope
            item["skill"] = skill_by_kb.get(int(kb["id"]))
            visible.append(item)
    return visible


async def create_kb(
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
    return await _create_kb_record(
        name=name,
        slug=slug,
        description=description,
        category=category,
        visibility=visibility,
        schema_md=schema_md,
        owner_scope=owner_scope,
        role=role,
    )


async def get_kb_detail(kb_id: int, *, owner_scope: str, role: str) -> dict[str, Any]:
    return await _get_kb_detail_record(kb_id, owner_scope=owner_scope, role=role)


async def update_kb(kb_id: int, patch: dict[str, Any], *, owner_scope: str, role: str) -> dict[str, Any]:
    await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    clean_patch = {k: v for k, v in patch.items() if v is not None}
    if clean_patch.get("visibility") == "public":
        await _ensure_can_publish_public(role)
    updated = await _repo_update_kb(kb_id, clean_patch)
    assert updated is not None
    if "visibility" in clean_patch:
        skill = await _repo_get_skill_by_kb(kb_id)
        if skill:
            await _repo_update_skill(int(skill["id"]), {"visibility": updated["visibility"]})
    return updated


async def delete_kb(kb_id: int, *, owner_scope: str, role: str) -> bool:
    await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    return await _repo_delete_kb(kb_id)


async def upload_sources(
    kb_id: int,
    entries: list[BundleFileEntry],
    *,
    owner_scope: str,
    role: str,
    auto_compile: bool = False,
    use_llm: bool = True,
) -> dict[str, Any]:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    if not entries:
        raise BusinessException("请至少选择一个有效文档文件", code=40070)

    created_ids: list[int] = []
    dedup_count = 0
    saved_items: list[dict[str, Any]] = []
    for entry in entries:
        src, deduplicated = await _repo_upsert_source(kb_id, entry, status_val="pending")
        saved_items.append(src)
        if deduplicated:
            dedup_count += 1
        else:
            created_ids.append(int(src["id"]))

    kb = await _refresh_kb_index_and_overview(
        kb,
        log_op="upload-raw" if created_ids else "",
        log_detail=f"新增 {len(created_ids)} 个原始文件（去重 {dedup_count} 个）" if created_ids else "",
    )

    compile_result = None
    if auto_compile and created_ids:
        compile_result = await compile_sources_into_wiki(
            kb_id,
            owner_scope=owner_scope,
            role=role,
            source_ids=created_ids,
            use_llm=use_llm,
        )

    return {
        "uploaded": len(created_ids),
        "deduplicated": dedup_count,
        "sources": saved_items,
        "compile_result": compile_result,
    }


async def delete_source(kb_id: int, source_id: int, *, owner_scope: str, role: str) -> bool:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    deleted = await _repo_delete_source(kb_id, source_id)
    if deleted:
        await _refresh_kb_index_and_overview(kb, log_op="delete-raw", log_detail=f"移除原始文件 #{source_id}")
    return deleted


async def get_wiki_page(kb_id: int, page_id: int, *, owner_scope: str, role: str) -> dict[str, Any]:
    await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=False)
    page = await _repo_get_page(kb_id, page_id)
    if page is None:
        raise BusinessException("Wiki 词条不存在", code=40411, status_code=404)
    return page


async def update_wiki_page(
    kb_id: int,
    page_id: int,
    patch: dict[str, Any],
    *,
    owner_scope: str,
    role: str,
) -> dict[str, Any]:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    cur = await _repo_get_page(kb_id, page_id)
    if cur is None:
        raise BusinessException("Wiki 词条不存在", code=40411, status_code=404)

    next_title = (patch.get("title") or cur["title"]).strip()[:200]
    next_type = (patch.get("page_type") or cur["page_type"]).strip()[:24]
    next_summary = patch["summary"].strip()[:500] if patch.get("summary") is not None else cur["summary"]
    next_md = patch["content_md"] if patch.get("content_md") is not None else cur["content_md"]

    updated = await _repo_upsert_page(
        kb_id,
        page_path=cur["page_path"],
        slug=cur["slug"],
        title=next_title,
        page_type=next_type,
        summary=next_summary,
        content_md=next_md,
        source_ids=cur.get("source_ids") or [],
    )
    await _refresh_kb_index_and_overview(
        kb,
        log_op="edit-wiki",
        log_detail=f"人工修订词条 [[{next_title}]] ({cur['page_path']})",
    )
    return updated


async def delete_wiki_page(kb_id: int, page_id: int, *, owner_scope: str, role: str) -> bool:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    cur = await _repo_get_page(kb_id, page_id)
    if cur is None:
        return False
    ok_del = await _repo_delete_page(kb_id, page_id)
    if ok_del:
        await _refresh_kb_index_and_overview(
            kb,
            log_op="delete-wiki",
            log_detail=f"删除词条 [[{cur['title']}]] ({cur['page_path']})",
        )
    return ok_del


async def publish_skill(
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
    return await _publish_skill_record(
        kb_id,
        owner_scope=owner_scope,
        role=role,
        name=name,
        slug=slug,
        description=description,
        triggers=triggers,
        skill_md=skill_md,
        version=version,
        visibility=visibility,
        is_enabled=is_enabled,
    )


async def update_skill(
    skill_id: int,
    patch: dict[str, Any],
    *,
    owner_scope: str,
    role: str,
) -> dict[str, Any]:
    skill = await _repo_get_skill(skill_id)
    if skill is None:
        raise BusinessException("Skill 不存在", code=40412, status_code=404)
    await _require_kb(int(skill["kb_id"]), owner_scope=owner_scope, role=role, write=True)
    clean_patch = {k: v for k, v in patch.items() if v is not None}
    if clean_patch.get("visibility") == "public":
        await _ensure_can_publish_public(role)
    updated = await _repo_update_skill(skill_id, clean_patch)
    assert updated is not None
    updated["kb_name"] = skill.get("kb_name", "")
    return updated
