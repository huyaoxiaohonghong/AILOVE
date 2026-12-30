from __future__ import annotations

import json
import logging
import posixpath
import re
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.exceptions import BusinessException
from app.services import ai_usage_service
from app.services.ai_config_service import resolve_runtime_config
from app.services.ai_providers import get_provider_adapter
from app.services.kb_file_parser import extract_wikilinks, slugify_text
from app.services.kb_store import (
    _append_log,
    _extract_summary_line,
    _now_bj_str,
    _now_utc_naive,
    _repo_list_pages,
    _repo_list_sources,
    _repo_get_skill_by_kb,
    _repo_update_kb,
    _repo_update_skill,
    _repo_update_source_status,
    _repo_upsert_page,
    _require_kb,
    build_default_skill_md,
    build_index_md,
)

logger = logging.getLogger(__name__)


def _split_markdown_sections(raw_text: str, filename: str) -> tuple[str, list[tuple[str, str]]]:
    """解析 Markdown/纯文本章节结构，返回 (doc_title, [(heading, body), ...])。"""
    lines = (raw_text or "").splitlines()
    doc_title = posixpath.splitext(filename)[0]
    sections: list[tuple[str, list[str]]] = []
    cur_heading = ""
    cur_body: list[str] = []

    for line in lines:
        m1 = re.match(r"^#\s+(.+)$", line)
        m2 = re.match(r"^#{2,3}\s+(.+)$", line)
        if m1 and doc_title == posixpath.splitext(filename)[0]:
            doc_title = m1.group(1).strip()[:120]
            continue
        if m2:
            if cur_body:
                sections.append((cur_heading or f"{doc_title} 概要", cur_body))
            cur_heading = m2.group(1).strip()[:120]
            cur_body = []
        else:
            cur_body.append(line)
    if cur_body:
        sections.append((cur_heading or doc_title, cur_body))

    normalized = [(h, "\n".join(b).strip()) for h, b in sections if "\n".join(b).strip()]
    if not normalized and raw_text.strip():
        normalized = [(doc_title, raw_text.strip())]
    return doc_title, normalized


def _deterministic_ingest_source(
    source: dict[str, Any],
    existing_titles: list[str],
) -> list[dict[str, Any]]:
    """无 LLM 密钥或纯离线环境下的结构化 LLM Wiki 编译器（生成 summary + concepts + 互链）。"""
    raw_text = str(source.get("raw_text") or "").strip()
    filename = str(source.get("filename") or "untitled.md")
    doc_title, sections = _split_markdown_sections(raw_text, filename)
    src_slug = slugify_text(doc_title, fallback="source")

    concept_drafts: list[dict[str, Any]] = []
    for idx, (sec_title, sec_body) in enumerate(sections[:5]):
        if len(sections) == 1 and sec_title == doc_title:
            break
        if len(sec_body) < 35:
            continue
        c_slug = slugify_text(sec_title, fallback=f"concept-{idx + 1}")
        concept_drafts.append(
            {
                "page_path": f"wiki/concepts/{c_slug}.md",
                "slug": c_slug,
                "title": sec_title,
                "page_type": "concept",
                "summary": _extract_summary_line(sec_body, 140),
                "raw_body": sec_body[:6000],
            }
        )

    concept_titles = [c["title"] for c in concept_drafts]
    summary_links = [f"- [[{t}]]" for t in concept_titles]
    for prev_t in existing_titles[:5]:
        if prev_t != doc_title and prev_t not in concept_titles and prev_t in raw_text:
            summary_links.append(f"- [[{prev_t}]]")

    summary_excerpt = raw_text[:3600]
    summary_content_parts = [
        f"# {doc_title}",
        "",
        f"> 原始来源：`raw/{source.get('rel_path') or filename}`",
        "",
        "## 核心摘要",
        _extract_summary_line(raw_text, 280),
        "",
    ]
    if summary_links:
        summary_content_parts.extend(["## 关联知识词条", *summary_links, ""])
    summary_content_parts.extend(["## 原文要点摘录", summary_excerpt, ""])

    results: list[dict[str, Any]] = [
        {
            "page_path": f"wiki/summaries/{src_slug}.md",
            "slug": src_slug,
            "title": doc_title,
            "page_type": "summary",
            "summary": _extract_summary_line(raw_text, 150),
            "content_md": "\n".join(summary_content_parts),
        }
    ]

    for c in concept_drafts:
        siblings = [t for t in concept_titles if t != c["title"]][:4]
        cross_lines = [f"- 来源总览：[[{doc_title}]]"]
        for sib in siblings:
            cross_lines.append(f"- 相关概念：[[{sib}]]")
        c_md = (
            f"# {c['title']}\n\n"
            f"> 提炼自：[[{doc_title}]] (`raw/{source.get('rel_path') or filename}`)\n\n"
            f"## 词条正文\n{c['raw_body']}\n\n"
            f"## 知识图谱关联\n" + "\n".join(cross_lines) + "\n"
        )
        results.append(
            {
                "page_path": c["page_path"],
                "slug": c["slug"],
                "title": c["title"],
                "page_type": "concept",
                "summary": c["summary"],
                "content_md": c_md,
            }
        )

    return results


async def _try_llm_ingest_source(
    kb: dict[str, Any],
    source: dict[str, Any],
    index_md: str,
    config_id: int | None = None,
    *,
    owner_scope: str = "web:0",
    role: str = "user",
) -> list[dict[str, Any]] | None:
    """尝试调用已配置真实大模型按照 SCHEMA.md 编译源文档（受每日 AI 配额守护）；失败时返回 None 回退确定性编译。"""
    cfg = await resolve_runtime_config(config_id=config_id)
    if not cfg.is_configured:
        return None
    adapter = get_provider_adapter(cfg.provider)
    if adapter is None:
        return None

    await ai_usage_service.check_daily_quota(owner_scope, role)
    user_type_part, _, raw_uid = owner_scope.partition(":")
    uid_int = int(raw_uid) if raw_uid.isdigit() else 0
    t0 = time.perf_counter()

    try:
        llm = adapter.build_chat_model(
            api_key=cfg.api_key,
            base_url=cfg.base_url,
            model_name=cfg.model_name,
            temperature=0.3,
            top_p=cfg.top_p,
            max_tokens=min(cfg.max_tokens, 4096),
            timeout_seconds=min(cfg.timeout_seconds, 60),
            streaming=False,
            extra_params=cfg.extra_params,
        )
        sys_msg = SystemMessage(
            content=(
                "你是 LLM Wiki 知识工程师。请严格遵循知识库 SCHEMA.md，"
                "将用户提供的原始资料编译为结构化 Markdown Wiki 词条。\n"
                "必须输出合法 JSON 对象（不要输出多余解释或 markdown 代码块外文本），结构如下：\n"
                '{"pages":[{"page_type":"summary|concept|entity","title":"词条标题",'
                '"summary":"一句话摘要(<120字)","content_md":"完整Markdown正文，用[[词条标题]]互链"}]}\n'
                "要求：\n"
                "1. 至少包含 1 篇 summary 页概述全文，并提炼 1~4 篇核心 concept/entity 页。\n"
                "2. 正文保留关键数据、步骤、案例，并在词条间互链 [[词条标题]]。\n"
            )
        )
        human_msg = HumanMessage(
            content=(
                f"【知识库 SCHEMA.md】\n{(kb.get('schema_md') or '')[:1500]}\n\n"
                f"【当前 index.md】\n{index_md[:1800]}\n\n"
                f"【待编译原始文件：{source.get('rel_path') or source.get('filename')}】\n"
                f"{str(source.get('raw_text') or '')[:14000]}"
            )
        )
        ai_msg = await llm.ainvoke([sys_msg, human_msg])
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        prompt_tok, comp_tok, total_tok = 0, 0, 0
        usage_meta = getattr(ai_msg, "usage_metadata", None)
        if isinstance(usage_meta, dict):
            prompt_tok = int(usage_meta.get("input_tokens", 0) or 0)
            comp_tok = int(usage_meta.get("output_tokens", 0) or 0)
            total_tok = int(usage_meta.get("total_tokens", 0) or (prompt_tok + comp_tok))
        else:
            resp_meta = getattr(ai_msg, "response_metadata", None)
            if isinstance(resp_meta, dict) and isinstance(resp_meta.get("token_usage"), dict):
                tu = resp_meta["token_usage"]
                prompt_tok = int(tu.get("prompt_tokens", 0) or 0)
                comp_tok = int(tu.get("completion_tokens", 0) or 0)
                total_tok = int(tu.get("total_tokens", 0) or (prompt_tok + comp_tok))
        await ai_usage_service.record_usage(
            owner_scope=owner_scope,
            user_type=user_type_part or "web",
            user_id=uid_int,
            username=owner_scope,
            session_id=f"kb_compile_{kb['id']}",
            persona_id=None,
            persona_name="LLM Wiki 编译器",
            provider=cfg.provider,
            model_name=cfg.model_name,
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            total_tokens=total_tok,
            latency_ms=latency_ms,
            is_stream=False,
            is_mock=False,
            call_status="success",
        )
        _, text = adapter.extract_chunk_deltas(ai_msg)
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        parsed = json.loads(cleaned)
        raw_pages = parsed.get("pages") if isinstance(parsed, dict) else None
        if not isinstance(raw_pages, list) or not raw_pages:
            return None

        dir_map = {"summary": "summaries", "concept": "concepts", "entity": "entities", "insight": "insights"}
        compiled: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_pages[:6]):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()[:200]
            content_md = str(item.get("content_md") or "").strip()
            if not title or not content_md:
                continue
            ptype = str(item.get("page_type") or "concept").strip().lower()
            if ptype not in dir_map:
                ptype = "concept"
            slug = slugify_text(title, fallback=f"page-{idx + 1}")
            compiled.append(
                {
                    "page_path": f"wiki/{dir_map[ptype]}/{slug}.md",
                    "slug": slug,
                    "title": title,
                    "page_type": ptype,
                    "summary": str(item.get("summary") or _extract_summary_line(content_md, 140))[:500],
                    "content_md": content_md,
                }
            )
        return compiled or None
    except BusinessException:
        raise
    except Exception as exc:
        logger.warning("LLM Wiki compile fell back to deterministic parser: %s", exc)
        return None


async def _refresh_kb_index_and_overview(
    kb: dict[str, Any], *, log_op: str = "", log_detail: str = ""
) -> dict[str, Any]:
    """确保 overview 页互链健康，重算 index.md、source_count/page_count，并同步 Skill 目录。"""
    kb_id = int(kb["id"])
    sources = await _repo_list_sources(kb_id, include_text=False)
    pages = await _repo_list_pages(kb_id, include_content=False)

    non_overview = [p for p in pages if p["page_path"] != "wiki/overview.md"]
    if non_overview:
        overview_lines = [
            f"# {kb['name']} · 知识全景总览",
            "",
            f"> {kb.get('description') or '全库主题导览与核心概念入口'}",
            "",
            "## 核心词条网络",
        ]
        for p in non_overview[:40]:
            overview_lines.append(f"- [[{p['title']}]] — {p.get('summary') or ''}")
        overview_lines.append("")
        await _repo_upsert_page(
            kb_id,
            page_path="wiki/overview.md",
            slug="overview",
            title=f"{kb['name']} 总览",
            page_type="overview",
            summary=f"{kb['name']} 全部知识词条导航入口（共 {len(non_overview)} 篇）",
            content_md="\n".join(overview_lines),
            source_ids=[],
        )
        pages = await _repo_list_pages(kb_id, include_content=False)

    new_index_md = build_index_md(kb["name"], pages)
    next_log = kb.get("log_md") or ""
    if log_op and log_detail:
        next_log = _append_log(next_log, log_op, log_detail)

    updated_kb = await _repo_update_kb(
        kb_id,
        {
            "index_md": new_index_md,
            "log_md": next_log,
            "source_count": len(sources),
            "page_count": len(pages),
        },
    )
    assert updated_kb is not None

    skill = await _repo_get_skill_by_kb(kb_id)
    if skill and "## 核心词条地图" in (skill.get("skill_md") or ""):
        refreshed_skill_md = build_default_skill_md(
            name=skill["name"],
            slug=skill["slug"],
            description=skill["description"],
            kb_slug=updated_kb["slug"],
            triggers=skill.get("triggers") or [],
            version=skill.get("version") or "1.0.0",
            index_md=new_index_md,
            pages=pages,
        )
        await _repo_update_skill(int(skill["id"]), {"skill_md": refreshed_skill_md})

    return updated_kb


async def compile_sources_into_wiki(
    kb_id: int,
    *,
    owner_scope: str,
    role: str,
    source_ids: list[int] | None = None,
    use_llm: bool = True,
    config_id: int | None = None,
    recompile_all: bool = False,
) -> dict[str, Any]:
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    sources = await _repo_list_sources(kb_id, include_text=True)
    if source_ids:
        wanted = set(source_ids)
        targets = [s for s in sources if int(s["id"]) in wanted]
    elif recompile_all:
        targets = list(sources)
    else:
        targets = [s for s in sources if s.get("ingest_status") != "ingested"]

    if not targets:
        raise BusinessException("没有需要编译入库的 raw/ 文件（可勾选全量重编）", code=40076)

    existing_pages = await _repo_list_pages(kb_id, include_content=False)
    existing_titles = [p["title"] for p in existing_pages]
    running_index = kb.get("index_md") or ""
    compiled_pages: list[dict[str, Any]] = []
    mode_used = "deterministic"

    for src in targets:
        try:
            drafts: list[dict[str, Any]] | None = None
            if use_llm:
                drafts = await _try_llm_ingest_source(
                    kb,
                    src,
                    running_index,
                    config_id=config_id,
                    owner_scope=owner_scope,
                    role=role,
                )
                if drafts:
                    mode_used = "llm"
            if not drafts:
                drafts = _deterministic_ingest_source(src, existing_titles)

            for d in drafts:
                saved_page = await _repo_upsert_page(
                    kb_id,
                    page_path=d["page_path"],
                    slug=d["slug"],
                    title=d["title"],
                    page_type=d["page_type"],
                    summary=d["summary"],
                    content_md=d["content_md"],
                    source_ids=[int(src["id"])],
                )
                compiled_pages.append(saved_page)
                if saved_page["title"] not in existing_titles:
                    existing_titles.append(saved_page["title"])

            await _repo_update_source_status(int(src["id"]), "ingested", "")
        except Exception as exc:
            await _repo_update_source_status(int(src["id"]), "failed", str(exc)[:300])
            raise

    updated_kb = await _refresh_kb_index_and_overview(
        kb,
        log_op="ingest",
        log_detail=(
            f"编译 {len(targets)} 份 raw/ 资料 ({mode_used}) -> "
            f"更新 {len(compiled_pages)} 篇 Wiki 词条"
        ),
    )
    updated_kb = await _repo_update_kb(kb_id, {"last_compiled_at": _now_utc_naive()})
    assert updated_kb is not None
    return {
        "compiled_sources": len(targets),
        "generated_pages": len(compiled_pages),
        "compile_mode": mode_used,
        "kb": updated_kb,
    }


async def file_insight_to_wiki(
    kb_id: int,
    *,
    title: str,
    content: str,
    source_question: str = "",
    owner_scope: str,
    role: str,
) -> dict[str, Any]:
    """将对话问答产生的高价值结论直接回流写入 wiki/insights/，实现越用越聪明。"""
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    clean_title = title.strip()[:200]
    slug = slugify_text(clean_title, fallback="insight")
    pages = await _repo_list_pages(kb_id, include_content=False)

    related = [f"[[{p['title']}]]" for p in pages if p["title"] in content][:5]
    parts = [f"# {clean_title}", ""]
    if source_question.strip():
        parts.extend([f"> 触发问题：{source_question.strip()}", ""])
    parts.extend([content.strip(), ""])
    if related:
        parts.extend(["## 关联词条", ", ".join(related), ""])

    page = await _repo_upsert_page(
        kb_id,
        page_path=f"wiki/insights/{slug}.md",
        slug=slug,
        title=clean_title,
        page_type="insight",
        summary=_extract_summary_line(content, 150),
        content_md="\n".join(parts),
        source_ids=[],
    )
    updated_kb = await _refresh_kb_index_and_overview(
        kb,
        log_op="query-insight",
        log_detail=f"沉淀问答洞察 [[{clean_title}]] -> {page['page_path']}",
    )
    return {"page": page, "kb": updated_kb}


async def lint_wiki(kb_id: int, *, owner_scope: str, role: str) -> dict[str, Any]:
    """巡检 LLM Wiki 图谱健康度：死链、孤立词条、空摘要、未编译源文件。"""
    kb = await _require_kb(kb_id, owner_scope=owner_scope, role=role, write=True)
    pages = await _repo_list_pages(kb_id, include_content=True)
    sources = await _repo_list_sources(kb_id, include_text=False)

    title_or_slug_map: dict[str, int] = {}
    inbound_count: dict[int, int] = {int(p["id"]): 0 for p in pages}
    for p in pages:
        title_or_slug_map[str(p["title"]).strip().lower()] = int(p["id"])
        title_or_slug_map[str(p["slug"]).strip().lower()] = int(p["id"])
        stem = posixpath.splitext(posixpath.basename(str(p.get("page_path") or "")))[0].strip().lower()
        if stem:
            title_or_slug_map[stem] = int(p["id"])

    raw_source_stems = {
        posixpath.splitext(str(s.get("filename") or ""))[0].strip().lower()
        for s in sources
        if s.get("filename")
    }

    dangling_links: list[dict[str, str]] = []
    short_pages: list[str] = []
    no_summary_pages: list[str] = []

    for p in pages:
        links = p.get("links") or extract_wikilinks(p.get("content_md") or "")
        for target in links:
            norm_target = target.strip().lower()
            tid = title_or_slug_map.get(norm_target)
            if tid is not None:
                if tid != int(p["id"]):
                    inbound_count[tid] = inbound_count.get(tid, 0) + 1
            elif norm_target not in raw_source_stems:
                dangling_links.append({"from": p["title"], "missing_target": target})

        if p["page_type"] != "overview" and len((p.get("content_md") or "").strip()) < 60:
            short_pages.append(p["title"])
        if not (p.get("summary") or "").strip():
            no_summary_pages.append(p["title"])

    orphan_pages = [
        p["title"]
        for p in pages
        if p["page_type"] != "overview" and inbound_count.get(int(p["id"]), 0) == 0 and len(pages) > 1
    ]
    pending_sources = [s["filename"] for s in sources if s.get("ingest_status") != "ingested"]

    penalty = (
        len(dangling_links) * 8
        + len(orphan_pages) * 5
        + len(pending_sources) * 10
        + len(short_pages) * 5
        + len(no_summary_pages) * 4
    )
    if not pages:
        score = 35 if sources else 60
    else:
        score = max(15, min(100, 100 - penalty))

    report = {
        "score": score,
        "total_pages": len(pages),
        "total_sources": len(sources),
        "orphan_pages": orphan_pages,
        "dangling_links": dangling_links,
        "pending_sources": pending_sources,
        "short_pages": short_pages,
        "no_summary_pages": no_summary_pages,
        "checked_at": _now_bj_str(),
    }
    next_log = _append_log(
        kb.get("log_md") or "",
        "lint",
        (
            f"Wiki 体检得分 {score}/100"
            f"（孤立 {len(orphan_pages)} / 死链 {len(dangling_links)} / 待编译 {len(pending_sources)}）"
        ),
    )
    await _repo_update_kb(
        kb_id,
        {
            "last_lint_score": score,
            "last_lint_report": report,
            "log_md": next_log,
        },
    )
    return report
