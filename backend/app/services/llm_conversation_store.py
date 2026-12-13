from __future__ import annotations

import logging
from collections import OrderedDict
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.exc import SQLAlchemyError

from app.db.mysql import get_session_factory
from app.db.redis import cache_delete, cache_get_json, cache_set_json
from app.models.ai_chat import AIConversation
from app.models.ai_chat import AIMessage as DBAIMessage
from app.services import ai_persona_service, love_profile_service

logger = logging.getLogger(__name__)

_SESSION_TTL_SECONDS = 86400
_BEIJING_TZ = timezone(timedelta(hours=8))
_MAX_FALLBACK_MEMORY = 256
_MAX_MEM_CONVERSATIONS = 256

# 当 Redis / MySQL 未启动时，使用进程内有界 LRU 内存字典降级保存多轮上下文与会话列表
_fallback_memory: OrderedDict[str, list[dict[str, str]]] = OrderedDict()
_mem_conversations: OrderedDict[str, dict[str, Any]] = OrderedDict()


def build_owner_scope(user_type: str, user_id: int) -> str:
    """会话归属作用域：不同账号的会话记忆互相隔离，防止通过 session_id 越权读取/清空他人上下文。"""
    return f"{(user_type or 'anon')[:16]}:{int(user_id or 0)}"


def _put_fallback_memory(key: str, value: list[dict[str, str]]) -> None:
    _fallback_memory[key] = value
    _fallback_memory.move_to_end(key)
    while len(_fallback_memory) > _MAX_FALLBACK_MEMORY:
        _fallback_memory.popitem(last=False)


def _put_mem_conversation(key: str, rec: dict[str, Any]) -> None:
    _mem_conversations[key] = rec
    _mem_conversations.move_to_end(key)
    while len(_mem_conversations) > _MAX_MEM_CONVERSATIONS:
        _mem_conversations.popitem(last=False)


def history_key(owner: str, session_id: str) -> str:
    return f"ailove:chat:history:{owner}:{session_id}"


async def get_history(session_id: str, owner: str) -> list[dict[str, str]]:
    key = history_key(owner, session_id)
    cached = await cache_get_json(key)
    if isinstance(cached, list):
        return cached
    return list(_fallback_memory.get(key, []))


async def save_history(
    session_id: str,
    history: list[dict[str, str]],
    owner: str,
    max_messages: int = 20,
) -> None:
    key = history_key(owner, session_id)
    trimmed = history[-max(2, max_messages) :]
    stored = await cache_set_json(key, trimmed, ttl_seconds=_SESSION_TTL_SECONDS)
    if not stored:
        _put_fallback_memory(key, trimmed)


async def clear_history(session_id: str, owner: str) -> None:
    key = history_key(owner, session_id)
    _fallback_memory.pop(key, None)
    await cache_delete(key)


async def persist_turn(
    *,
    session_id: str,
    user_type: str,
    user_id: int,
    model_name: str,
    user_content: str,
    assistant_content: str,
    token_usage: int = 0,
    persona_id: int | None = None,
    persona_name: str = "",
) -> None:
    """将会话与问答消息持久化到 MySQL（MySQL 不可用时降级保存至有界内存会话仓库）。"""
    now = datetime.now(UTC).replace(tzinfo=None)
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    clean_pname = (persona_name or "")[:64]
    try:
        factory = get_session_factory()
        async with factory() as session:
            conv = (
                await session.execute(
                    select(AIConversation).where(AIConversation.session_id == session_id)
                )
            ).scalar_one_or_none()
            if conv is None:
                conv = AIConversation(
                    session_id=session_id,
                    user_type=utype,
                    user_id=uid,
                    title=user_content.strip().replace("\n", " ")[:60] or "新对话",
                    model_name=model_name[:64],
                    persona_id=persona_id,
                    persona_name=clean_pname,
                    is_pinned=False,
                )
                session.add(conv)
                await session.flush()
            elif conv.user_id != uid or conv.user_type != utype:
                return
            else:
                conv.model_name = model_name[:64]
                conv.persona_id = persona_id
                conv.persona_name = clean_pname
                conv.updated_at = now

            session.add(
                DBAIMessage(
                    conversation_id=conv.id,
                    role="user",
                    content=user_content,
                    token_usage=0,
                )
            )
            session.add(
                DBAIMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content=assistant_content,
                    token_usage=token_usage,
                )
            )
            await session.commit()
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI chat DB persistence fallback to mem: %s", exc)
        mem_key = f"{build_owner_scope(utype, uid)}:{session_id}"
        now_iso = datetime.now(UTC).isoformat()
        rec = _mem_conversations.get(mem_key)
        if rec is None:
            rec = {
                "session_id": session_id,
                "user_type": utype,
                "user_id": uid,
                "title": user_content.strip().replace("\n", " ")[:60] or "新对话",
                "model_name": model_name[:64],
                "persona_id": persona_id,
                "persona_name": clean_pname,
                "is_pinned": False,
                "messages": [],
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        else:
            rec["model_name"] = model_name[:64]
            rec["persona_id"] = persona_id
            rec["persona_name"] = clean_pname
            rec["updated_at"] = now_iso
        rec["messages"].append(
            {
                "role": "user",
                "content": user_content,
                "token_usage": 0,
                "created_at": now_iso,
            }
        )
        rec["messages"].append(
            {
                "role": "assistant",
                "content": assistant_content,
                "token_usage": token_usage,
                "created_at": now_iso,
            }
        )
        _put_mem_conversation(mem_key, rec)


async def list_conversations(
    user_type: str, user_id: int, limit: int = 30
) -> list[dict[str, Any]]:
    """列出当前用户本人的 AI 历史会话（置顶优先，其次按最近活跃倒序）。"""
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    try:
        factory = get_session_factory()
        async with factory() as session:
            stmt = (
                select(AIConversation)
                .where(
                    AIConversation.user_type == utype,
                    AIConversation.user_id == uid,
                )
                .order_by(
                    desc(AIConversation.is_pinned),
                    desc(AIConversation.updated_at),
                    desc(AIConversation.id),
                )
                .limit(limit)
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [
                {
                    "session_id": r.session_id,
                    "title": r.title,
                    "model_name": r.model_name,
                    "persona_id": r.persona_id,
                    "persona_name": r.persona_name or "",
                    "is_pinned": bool(r.is_pinned),
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                    "updated_at": r.updated_at.isoformat() if r.updated_at else "",
                }
                for r in rows
            ]
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI conversations DB list fallback to mem: %s", exc)
        items = [
            {
                "session_id": rec["session_id"],
                "title": rec["title"],
                "model_name": rec["model_name"],
                "persona_id": rec.get("persona_id"),
                "persona_name": rec.get("persona_name", ""),
                "is_pinned": bool(rec.get("is_pinned", False)),
                "created_at": rec["created_at"],
                "updated_at": rec["updated_at"],
            }
            for rec in _mem_conversations.values()
            if rec["user_type"] == utype and rec["user_id"] == uid
        ]
        items.sort(key=lambda x: (x["is_pinned"], x["updated_at"]), reverse=True)
        return items[:limit]


async def get_conversation_messages(
    session_id: str, user_type: str, user_id: int
) -> dict[str, Any] | None:
    """获取指定会话全部消息，并自动预热 Redis 短期多轮上下文缓存。"""
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    owner = build_owner_scope(utype, uid)
    try:
        factory = get_session_factory()
        async with factory() as session:
            conv = (
                await session.execute(
                    select(AIConversation).where(
                        AIConversation.session_id == session_id,
                        AIConversation.user_type == utype,
                        AIConversation.user_id == uid,
                    )
                )
            ).scalar_one_or_none()
            if conv is None:
                return None
            msgs = (
                await session.execute(
                    select(DBAIMessage)
                    .where(DBAIMessage.conversation_id == conv.id)
                    .order_by(DBAIMessage.id.asc())
                )
            ).scalars().all()
            msg_list = [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "token_usage": m.token_usage,
                    "created_at": m.created_at.isoformat() if m.created_at else "",
                }
                for m in msgs
            ]
            await save_history(
                session_id,
                [{"role": m.role, "content": m.content} for m in msgs[-20:]],
                owner,
            )
            return {
                "session_id": conv.session_id,
                "title": conv.title,
                "model_name": conv.model_name,
                "persona_id": conv.persona_id,
                "persona_name": conv.persona_name or "",
                "is_pinned": bool(conv.is_pinned),
                "messages": msg_list,
            }
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI conversation messages DB read fallback to mem: %s", exc)
        mem_key = f"{owner}:{session_id}"
        rec = _mem_conversations.get(mem_key)
        if rec is None:
            return None
        msgs = rec["messages"]
        await save_history(
            session_id,
            [{"role": m["role"], "content": m["content"]} for m in msgs[-20:]],
            owner,
        )
        return {
            "session_id": rec["session_id"],
            "title": rec["title"],
            "model_name": rec["model_name"],
            "persona_id": rec.get("persona_id"),
            "persona_name": rec.get("persona_name", ""),
            "is_pinned": bool(rec.get("is_pinned", False)),
            "messages": list(msgs),
        }


async def get_conversations_messages_batch(
    session_ids: list[str], user_type: str, user_id: int
) -> dict[str, dict[str, Any]]:
    """批量拉取多个会话及其消息（2 次 IN SQL 查询，不写入 Redis 热缓存）。"""
    clean_sids = list(dict.fromkeys(s for s in session_ids if s))
    if not clean_sids:
        return {}
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    owner = build_owner_scope(utype, uid)
    try:
        factory = get_session_factory()
        async with factory() as session:
            convs = (
                await session.execute(
                    select(AIConversation).where(
                        AIConversation.user_type == utype,
                        AIConversation.user_id == uid,
                        AIConversation.session_id.in_(clean_sids),
                    )
                )
            ).scalars().all()
            if not convs:
                return {}
            conv_ids = [c.id for c in convs]
            msgs = (
                await session.execute(
                    select(DBAIMessage)
                    .where(DBAIMessage.conversation_id.in_(conv_ids))
                    .order_by(DBAIMessage.conversation_id.asc(), DBAIMessage.id.asc())
                )
            ).scalars().all()
            msgs_by_conv: dict[int, list[dict[str, Any]]] = {}
            for m in msgs:
                msgs_by_conv.setdefault(int(m.conversation_id), []).append(
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": m.content,
                        "token_usage": m.token_usage,
                        "created_at": m.created_at.isoformat() if m.created_at else "",
                    }
                )
            return {
                c.session_id: {
                    "session_id": c.session_id,
                    "title": c.title,
                    "model_name": c.model_name,
                    "persona_id": c.persona_id,
                    "persona_name": c.persona_name or "",
                    "is_pinned": bool(c.is_pinned),
                    "messages": msgs_by_conv.get(int(c.id), []),
                }
                for c in convs
            }
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI batch conversation messages DB read fallback to mem: %s", exc)
        out: dict[str, dict[str, Any]] = {}
        for sid in clean_sids:
            rec = _mem_conversations.get(f"{owner}:{sid}")
            if rec is None:
                continue
            out[sid] = {
                "session_id": rec["session_id"],
                "title": rec["title"],
                "model_name": rec["model_name"],
                "persona_id": rec.get("persona_id"),
                "persona_name": rec.get("persona_name", ""),
                "is_pinned": bool(rec.get("is_pinned", False)),
                "messages": list(rec["messages"]),
            }
        return out


async def update_conversation(
    session_id: str,
    user_type: str,
    user_id: int,
    *,
    title: str | None = None,
    is_pinned: bool | None = None,
    persona_id: int | None = None,
    clear_persona: bool = False,
) -> dict[str, Any] | None:
    """更新会话标题、置顶状态或绑定智能体。"""
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    clean_title = title.strip()[:120] if title is not None else None
    resolved_persona_name: str | None = None
    if clear_persona:
        persona_id = None
        resolved_persona_name = ""
    elif persona_id is not None:
        persona = await ai_persona_service.get_persona(persona_id, require_enabled=False)
        persona_id = int(persona["id"])
        resolved_persona_name = str(persona["name"])[:64]

    try:
        factory = get_session_factory()
        async with factory() as session:
            conv = (
                await session.execute(
                    select(AIConversation).where(
                        AIConversation.session_id == session_id,
                        AIConversation.user_type == utype,
                        AIConversation.user_id == uid,
                    )
                )
            ).scalar_one_or_none()
            if conv is None:
                return None
            if clean_title is not None:
                conv.title = clean_title or "新对话"
            if is_pinned is not None:
                conv.is_pinned = bool(is_pinned)
            if clear_persona or persona_id is not None:
                conv.persona_id = persona_id
                conv.persona_name = resolved_persona_name or ""
            await session.commit()
            return {
                "session_id": conv.session_id,
                "title": conv.title,
                "model_name": conv.model_name,
                "persona_id": conv.persona_id,
                "persona_name": conv.persona_name or "",
                "is_pinned": bool(conv.is_pinned),
            }
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI conversation update fallback to mem: %s", exc)
        mem_key = f"{build_owner_scope(utype, uid)}:{session_id}"
        rec = _mem_conversations.get(mem_key)
        if rec is None:
            return None
        if clean_title is not None:
            rec["title"] = clean_title or "新对话"
        if is_pinned is not None:
            rec["is_pinned"] = bool(is_pinned)
        if clear_persona or persona_id is not None:
            rec["persona_id"] = persona_id
            rec["persona_name"] = resolved_persona_name or ""
        return {
            "session_id": rec["session_id"],
            "title": rec["title"],
            "model_name": rec["model_name"],
            "persona_id": rec.get("persona_id"),
            "persona_name": rec.get("persona_name", ""),
            "is_pinned": bool(rec.get("is_pinned", False)),
        }


async def delete_conversation(
    session_id: str, user_type: str, user_id: int
) -> bool:
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    owner = build_owner_scope(utype, uid)
    deleted = False
    try:
        factory = get_session_factory()
        async with factory() as session:
            conv = (
                await session.execute(
                    select(AIConversation).where(
                        AIConversation.session_id == session_id,
                        AIConversation.user_type == utype,
                        AIConversation.user_id == uid,
                    )
                )
            ).scalar_one_or_none()
            if conv is None:
                return False
            await session.delete(conv)
            await session.commit()
            deleted = True
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("AI conversation delete fallback to mem: %s", exc)
        mem_key = f"{owner}:{session_id}"
        deleted = _mem_conversations.pop(mem_key, None) is not None

    await clear_history(session_id, owner)
    return deleted


async def purge_all_user_conversations(user_type: str, user_id: int) -> int:
    """彻底清空指定用户的全部历史会话记录与 Redis 上下文缓存（数据主权一键销毁）。"""
    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    owner = build_owner_scope(utype, uid)
    convs = await list_conversations(utype, uid, limit=500)
    session_ids = [c["session_id"] for c in convs if c.get("session_id")]
    removed = 0
    try:
        factory = get_session_factory()
        async with factory() as session:
            res = await session.execute(
                delete(AIConversation).where(
                    AIConversation.user_type == utype,
                    AIConversation.user_id == uid,
                )
            )
            await session.commit()
            removed = int(res.rowcount or 0)
    except (SQLAlchemyError, OSError) as exc:
        logger.debug("LLM DB conversation purge skipped (fallback to memory): %s", exc)

    prefix = f"{owner}:"
    for k in [key for key in _mem_conversations if key.startswith(prefix)]:
        _mem_conversations.pop(k, None)
        removed += 1

    for sid in session_ids:
        await clear_history(sid, owner)
    return max(removed, len(session_ids))


async def export_user_journal_markdown(user_type: str, user_id: int) -> dict[str, Any]:
    """将当前用户的情感档案、收藏话术与历史对话导出为整洁可读的私密 Markdown 手账。"""
    from app.services import favorite_reply_service  # noqa: PLC0415

    utype = (user_type or "web")[:16]
    uid = int(user_id or 0)
    profile = await love_profile_service.get_love_profile(utype, uid)
    favorites = await favorite_reply_service.list_favorites(utype, uid, limit=200)
    convs = await list_conversations(utype, uid, limit=200)
    details_by_sid = await get_conversations_messages_batch(
        [c["session_id"] for c in convs if c.get("session_id")],
        utype,
        uid,
    )

    lines: list[str] = [
        "# AILOVE 我的私密情感手账",
        "",
        f"> 导出时间：{datetime.now(_BEIJING_TZ).strftime('%Y-%m-%d %H:%M:%S')} (北京时间)",
        "",
        "---",
        "",
        "## 一、个人情感背景档案",
        "",
    ]
    if profile.get("is_configured"):
        if profile.get("relationship_stage_label"):
            lines.append(f"- **当前阶段**：{profile['relationship_stage_label']}")
        if profile.get("partner_nickname"):
            lines.append(f"- **对方称呼**：{profile['partner_nickname']}")
        if profile.get("partner_traits"):
            lines.append(f"- **对方特点**：{'、'.join(profile['partner_traits'])}")
        if profile.get("my_traits"):
            lines.append(f"- **我的特点**：{'、'.join(profile['my_traits'])}")
        if profile.get("relationship_goal"):
            lines.append(f"- **核心诉求**：{profile['relationship_goal']}")
        if profile.get("communication_taboos"):
            lines.append(f"- **沟通雷区**：{profile['communication_taboos']}")
        if profile.get("background_notes"):
            lines.append(f"- **背景补充**：{profile['background_notes']}")
    else:
        lines.append("_暂未填写个人情感背景记忆卡_")

    lines.extend(["", "---", "", f"## 二、高情商话术收藏夹（共 {len(favorites)} 条）", ""])
    if favorites:
        for idx, fav in enumerate(favorites, 1):
            tag = fav.get("scene_label") or fav.get("category") or "收藏"
            lines.append(f"{idx}. **[{tag}]** {fav['content']}")
            if fav.get("note"):
                lines.append(f"   - 备注：{fav['note']}")
    else:
        lines.append("_暂无收藏话术_")

    lines.extend(["", "---", "", f"## 三、情感咨询历史手账（共 {len(convs)} 个会话）", ""])
    if convs:
        for conv in convs:
            detail = details_by_sid.get(conv["session_id"])
            if not detail:
                continue
            pin_flag = "📌 " if detail.get("is_pinned") else ""
            pname = f" · {detail['persona_name']}" if detail.get("persona_name") else ""
            lines.append(f"### {pin_flag}{detail['title']}{pname}")
            lines.append("")
            for msg in detail.get("messages", []):
                role_label = "🗣️ **我**" if msg["role"] == "user" else "💘 **AI 导师**"
                lines.append(f"{role_label}：")
                lines.append("")
                lines.append(str(msg.get("content", "")))
                lines.append("")
            lines.append("---")
            lines.append("")
    else:
        lines.append("_暂无保存的云端历史会话（无痕模式对话不会出现在此导出中）_")

    ts_name = datetime.now(_BEIJING_TZ).strftime("%Y%m%d_%H%M")
    return {
        "filename": f"ailove_journal_{ts_name}.md",
        "markdown": "\n".join(lines),
        "stats": {
            "has_love_profile": bool(profile.get("is_configured")),
            "favorite_count": len(favorites),
            "conversation_count": len(convs),
        },
    }
