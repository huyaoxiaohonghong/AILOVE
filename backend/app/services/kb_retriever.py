from __future__ import annotations

import posixpath
import re
from typing import Any

from app.core.exceptions import BusinessException
from app.core.permissions import has_permission
from app.services.kb_file_parser import extract_wikilinks, parse_skill_md_frontmatter
from app.services.kb_store import (
    _SKILL_CMD_RE,
    _STOPWORDS,
    _extract_summary_line,
    _repo_get_kbs_by_ids,
    _repo_get_skill,
    _repo_inc_skill_usage,
    _repo_list_pages,
    _repo_list_skills,
    _repo_list_sources,
    _require_kb,
    _role_permissions,
)


def _tokenize_query(text: str) -> list[str]:
    clean = (text or "").lower().strip()
    if not clean:
        return []
    tokens: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        t = tok.strip()
        if len(t) >= 2 and t not in _STOPWORDS and t not in seen:
            seen.add(t)
            tokens.append(t)

    for en in re.findall(r"[a-z0-9_+-]{2,}", clean):
        _add(en)

    for run in re.findall(r"[\u4e00-\u9fff]+", clean):
        if len(run) <= 6:
            _add(run)
        for n in (2, 3, 4):
            if len(run) >= n:
                for i in range(len(run) - n + 1):
                    _add(run[i : i + n])
        if len(tokens) > 40:
            break
    return tokens[:45]


async def _list_callable_skills_with_kbs(
    *, owner_scope: str, role: str
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    all_skills = await _repo_list_skills()
    perms = await _role_permissions(role)
    can_admin_view = has_permission(perms, "kb:view") or has_permission(perms, "kb:manage")
    allowed: list[dict[str, Any]] = [
        sk
        for sk in all_skills
        if sk.get("is_enabled", True)
        and (sk.get("visibility") == "public" or sk["owner_scope"] == owner_scope or can_admin_view)
    ]
    if not allowed:
        return [], {}

    kbs_by_id = await _repo_get_kbs_by_ids([int(sk["kb_id"]) for sk in allowed])
    out: list[dict[str, Any]] = []
    for sk in allowed:
        kb = kbs_by_id.get(int(sk["kb_id"]))
        item = dict(sk)
        item["kb_name"] = kb["name"] if kb else sk["name"]
        item["page_count"] = int(kb.get("page_count") or 0) if kb else 0
        item["source_count"] = int(kb.get("source_count") or 0) if kb else 0
        item["is_owner"] = sk["owner_scope"] == owner_scope
        out.append(item)
    return out, kbs_by_id


async def list_callable_skills(*, owner_scope: str, role: str) -> list[dict[str, Any]]:
    skills, _ = await _list_callable_skills_with_kbs(owner_scope=owner_scope, role=role)
    return skills


def _score_skill_match(skill: dict[str, Any], query: str, index_md: str) -> float:
    q_lower = query.lower()
    score = 0.0
    if skill["slug"].lower() in q_lower:
        score += 10.0
    if skill["name"].lower() in q_lower:
        score += 10.0
    for trig in skill.get("triggers") or []:
        t_clean = str(trig).strip().lower()
        if t_clean and t_clean in q_lower:
            score += 8.0

    q_tokens = _tokenize_query(query)
    trig_str = " ".join(skill.get("triggers") or [])
    haystack = f"{skill.get('description', '')} {trig_str} {index_md[:2500]}".lower()
    for tok in q_tokens:
        if tok in haystack:
            score += 2.5
    return score


def _retrieve_wiki_evidence(
    pages: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    query: str,
    *,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """沿 LLM Wiki 页面评分 + 1 跳 [[wikilinks]] 图谱扩展收集引用证据。"""
    q_tokens = _tokenize_query(query)
    q_lower = query.lower()

    scored: list[tuple[float, dict[str, Any]]] = []
    page_by_key: dict[str, dict[str, Any]] = {}
    for p in pages:
        stem = posixpath.splitext(posixpath.basename(str(p.get("page_path") or "")))[0].strip().lower()
        page_by_key[str(p["title"]).strip().lower()] = p
        page_by_key[str(p["slug"]).strip().lower()] = p
        if stem:
            page_by_key[stem] = p

        score = 0.0
        title_l = str(p.get("title") or "").lower()
        slug_l = str(p.get("slug") or "").lower()
        summary_l = str(p.get("summary") or "").lower()
        content_l = str(p.get("content_md") or "").lower()

        if title_l and title_l in q_lower:
            score += 12.0
        if stem and stem != title_l and stem in q_lower:
            score += 10.0
        for tok in q_tokens:
            if tok in title_l:
                score += 4.0
            if stem and stem != title_l and tok in stem:
                score += 3.5
            if tok in slug_l:
                score += 3.0
            if tok in summary_l:
                score += 2.5
            if tok in content_l:
                score += 1.0
        if p.get("page_type") == "insight" and score > 0:
            score += 1.5
        scored.append((score, p))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    picked: list[tuple[float, dict[str, Any], str]] = []
    picked_ids: set[int] = set()

    for sc, p in scored[:top_k]:
        if sc > 0 or len(picked) == 0:
            picked.append((round(sc, 1), p, "direct"))
            picked_ids.add(int(p["id"]))

    if not picked and pages:
        for p in pages[:top_k]:
            picked.append((0.0, p, "overview"))
            picked_ids.add(int(p["id"]))

    hop_added = 0
    for _, base_p, _ in list(picked):
        if hop_added >= 2:
            break
        links = base_p.get("links") or extract_wikilinks(base_p.get("content_md") or "")
        for target in links:
            neighbor = page_by_key.get(target.strip().lower())
            if neighbor and int(neighbor["id"]) not in picked_ids:
                picked.append((0.5, neighbor, "wikilink"))
                picked_ids.add(int(neighbor["id"]))
                hop_added += 1
                if hop_added >= 2:
                    break

    evidence: list[dict[str, Any]] = []
    for sc, p, via in picked:
        evidence.append(
            {
                "page_id": int(p["id"]),
                "page_path": p["page_path"],
                "title": p["title"],
                "page_type": p["page_type"],
                "summary": p.get("summary") or "",
                "score": sc,
                "via": via,
                "content_md": str(p.get("content_md") or "")[:1400],
                "excerpt": _extract_summary_line(p.get("content_md") or p.get("summary") or "", 180),
            }
        )

    if not evidence and sources:
        for s in sources[:2]:
            txt = str(s.get("raw_text") or "")
            evidence.append(
                {
                    "page_id": 0,
                    "page_path": f"raw/{s.get('rel_path') or s['filename']}",
                    "title": s["filename"],
                    "page_type": "raw_fallback",
                    "summary": _extract_summary_line(txt, 140),
                    "score": 1.0,
                    "via": "raw_fallback",
                    "content_md": txt[:1500],
                    "excerpt": _extract_summary_line(txt, 180),
                }
            )
    return evidence


async def test_skill_query(
    skill_id: int,
    *,
    query: str,
    top_k: int = 4,
    owner_scope: str,
    role: str,
) -> dict[str, Any]:
    skill = await _repo_get_skill(skill_id)
    if skill is None:
        raise BusinessException("Skill 不存在", code=40412, status_code=404)
    kb = await _require_kb(int(skill["kb_id"]), owner_scope=owner_scope, role=role, write=False)
    pages = await _repo_list_pages(int(kb["id"]), include_content=True)
    sources = await _repo_list_sources(int(kb["id"]), include_text=True)
    evidence = _retrieve_wiki_evidence(pages, sources, query, top_k=top_k)
    return {
        "skill": skill,
        "kb_name": kb["name"],
        "query": query,
        "citations": evidence,
    }


async def resolve_and_execute_skills(
    user_message: str,
    *,
    owner_scope: str,
    role: str,
    skill_ids: list[int] | None = None,
    auto_match_skills: bool = True,
) -> tuple[list[str], list[dict[str, Any]]]:
    """在 AI 对话/流式回复前自动或显式调用已挂载的知识库 Skill，组装 Grounded Wiki 上下文与引用溯源。"""
    callable_skills, kbs_by_id = await _list_callable_skills_with_kbs(
        owner_scope=owner_scope, role=role
    )
    if not callable_skills:
        return [], []

    skill_by_id = {int(s["id"]): s for s in callable_skills}
    skill_by_slug = {str(s["slug"]).lower(): s for s in callable_skills}

    chosen: list[tuple[dict[str, Any], str]] = []
    seen_ids: set[int] = set()

    for sid in (skill_ids or [])[:3]:
        sk = skill_by_id.get(int(sid))
        if sk and int(sk["id"]) not in seen_ids:
            chosen.append((sk, "manual"))
            seen_ids.add(int(sk["id"]))

    for match in _SKILL_CMD_RE.finditer(user_message or ""):
        slug_key = match.group(1).lower()
        sk = skill_by_slug.get(slug_key)
        if sk and int(sk["id"]) not in seen_ids:
            chosen.append((sk, "command"))
            seen_ids.add(int(sk["id"]))
            if len(chosen) >= 3:
                break

    if not chosen and auto_match_skills:
        scored_skills: list[tuple[float, dict[str, Any]]] = []
        for sk in callable_skills:
            kb = kbs_by_id.get(int(sk["kb_id"]))
            sc = _score_skill_match(sk, user_message, kb.get("index_md", "") if kb else "")
            if sc >= 6.0:
                scored_skills.append((sc, sk))
        scored_skills.sort(key=lambda pair: (-pair[0], -int(pair[1]["id"])))
        for _, sk in scored_skills[:2]:
            chosen.append((sk, "auto_trigger"))

    if not chosen:
        return [], []

    blocks: list[str] = []
    invoked_meta: list[dict[str, Any]] = []

    for sk, reason in chosen[:3]:
        kb_id = int(sk["kb_id"])
        kb = kbs_by_id.get(kb_id)
        if kb is None:
            continue
        pages = await _repo_list_pages(kb_id, include_content=True)
        sources = await _repo_list_sources(kb_id, include_text=True)
        evidence = _retrieve_wiki_evidence(pages, sources, user_message, top_k=4)

        _, skill_body = parse_skill_md_frontmatter(sk.get("skill_md") or "")
        skill_inst = (skill_body or sk.get("skill_md") or "")[:900]
        index_preview = (kb.get("index_md") or "")[:650]

        evidence_parts: list[str] = []
        budget = 3200
        for ev in evidence:
            snippet = f"### [词条] {ev['title']} ({ev['page_path']})\n{ev['content_md']}\n"
            if len(snippet) > budget and evidence_parts:
                break
            evidence_parts.append(snippet[:budget])
            budget -= len(snippet[:budget])
            if budget <= 180:
                break

        block = (
            f"【已调用知识库 Skill：{sk['name']} (/skill:{sk['slug']})】\n"
            f"技能指令摘要：\n{skill_inst}\n\n"
            f"知识目录概览 (index.md)：\n{index_preview}\n\n"
            f"命中 Wiki 词条上下文：\n{''.join(evidence_parts)}\n"
            "引用规则：回答优先依据上述命中 Wiki 词条内容，并在相关结论后使用 [词条标题] 标明出处；"
            "若词条未涵盖具体细节，请诚实说明。"
        )
        blocks.append(block)
        await _repo_inc_skill_usage(int(sk["id"]))

        invoked_meta.append(
            {
                "id": int(sk["id"]),
                "slug": sk["slug"],
                "name": sk["name"],
                "kb_id": kb_id,
                "kb_name": kb["name"],
                "match_reason": reason,
                "citations": [
                    {
                        "page_id": ev["page_id"],
                        "page_path": ev["page_path"],
                        "title": ev["title"],
                        "page_type": ev["page_type"],
                        "score": ev["score"],
                        "via": ev["via"],
                        "excerpt": ev["excerpt"],
                    }
                    for ev in evidence
                ],
            }
        )

    return blocks, invoked_meta
