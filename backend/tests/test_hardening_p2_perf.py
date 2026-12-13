from __future__ import annotations

import time

import pytest

from app.services import llm_conversation_store, session_service
from app.services.llm_service import llm_service


@pytest.mark.asyncio
async def test_journal_export_uses_batched_message_fetch(monkeypatch: pytest.MonkeyPatch):
    utype = "web"
    uid = 9901
    sids = ["p2_batch_s1", "p2_batch_s2", "p2_batch_s3"]
    try:
        for idx, sid in enumerate(sids, 1):
            await llm_service._persist_turn(
                session_id=sid,
                user_type=utype,
                user_id=uid,
                model_name="deepseek-chat",
                user_content=f"P2批量测试问题 #{idx} ({sid})",
                assistant_content=f"P2批量测试回复 #{idx}",
                token_usage=25,
                persona_name="高情商恋爱军师",
            )
        await llm_service.update_conversation("p2_batch_s2", utype, uid, is_pinned=True)

        batch = await llm_conversation_store.get_conversations_messages_batch(sids, utype, uid)
        assert set(batch.keys()) == set(sids)
        assert len(batch["p2_batch_s2"]["messages"]) == 2
        assert batch["p2_batch_s2"]["is_pinned"] is True

        async def _forbid_n_plus_one(*_args, **_kwargs):
            raise AssertionError("export_user_journal_markdown must not call get_conversation_messages per session")

        monkeypatch.setattr(llm_conversation_store, "get_conversation_messages", _forbid_n_plus_one)

        journal = await llm_service.export_user_journal_markdown(utype, uid)
        md = journal["markdown"]
        assert journal["stats"]["conversation_count"] >= 3
        assert "📌 P2批量测试问题 #2" in md
        for idx in (1, 2, 3):
            assert f"P2批量测试回复 #{idx}" in md
    finally:
        await llm_service.purge_all_user_conversations(utype, uid)


def test_llm_memory_fallbacks_are_bounded_lru():
    orig_hist = list(llm_conversation_store._fallback_memory.items())
    orig_convs = list(llm_conversation_store._mem_conversations.items())
    try:
        llm_conversation_store._fallback_memory.clear()
        llm_conversation_store._mem_conversations.clear()

        for i in range(300):
            llm_conversation_store._put_fallback_memory(
                f"p2_lru_hist_{i}", [{"role": "user", "content": f"m{i}"}]
            )
            llm_conversation_store._put_mem_conversation(
                f"p2_lru_conv_{i}",
                {
                    "session_id": f"s_{i}",
                    "user_type": "web",
                    "user_id": 9902,
                    "title": f"t_{i}",
                    "model_name": "deepseek-chat",
                    "messages": [],
                    "created_at": "2026-12-13T00:00:00",
                    "updated_at": "2026-12-13T00:00:00",
                },
            )

        assert len(llm_conversation_store._fallback_memory) <= llm_conversation_store._MAX_FALLBACK_MEMORY
        assert len(llm_conversation_store._mem_conversations) <= llm_conversation_store._MAX_MEM_CONVERSATIONS
        assert "p2_lru_hist_299" in llm_conversation_store._fallback_memory
        assert "p2_lru_hist_0" not in llm_conversation_store._fallback_memory
        assert "p2_lru_conv_299" in llm_conversation_store._mem_conversations
        assert "p2_lru_conv_0" not in llm_conversation_store._mem_conversations
    finally:
        llm_conversation_store._fallback_memory.clear()
        llm_conversation_store._fallback_memory.update(orig_hist)
        llm_conversation_store._mem_conversations.clear()
        llm_conversation_store._mem_conversations.update(orig_convs)


def test_session_auth_guard_prunes_expired_and_caps_size():
    orig_fails = dict(session_service._mem_fail_counts)
    orig_locks = dict(session_service._mem_locks)
    now = time.time()
    try:
        session_service._mem_fail_counts.clear()
        session_service._mem_locks.clear()

        for i in range(20):
            session_service._mem_fail_counts[f"p2_guard_exp_{i}"] = (now - 60, 1)
            session_service._mem_locks[f"p2_guard_exp_{i}"] = now - 60
        for i in range(1100):
            session_service._mem_fail_counts[f"p2_guard_act_{i}"] = (now + 60 + i, 2)
            session_service._mem_locks[f"p2_guard_act_{i}"] = now + 60 + i

        session_service._prune_mem_auth_guards(now=now)

        assert all(not k.startswith("p2_guard_exp_") for k in session_service._mem_fail_counts)
        assert all(not k.startswith("p2_guard_exp_") for k in session_service._mem_locks)
        assert len(session_service._mem_fail_counts) <= session_service._MAX_MEM_AUTH_GUARD_KEYS
        assert len(session_service._mem_locks) <= session_service._MAX_MEM_AUTH_GUARD_KEYS
        assert "p2_guard_act_1099" in session_service._mem_fail_counts
        assert "p2_guard_act_0" not in session_service._mem_fail_counts
        assert "p2_guard_act_1099" in session_service._mem_locks
        assert "p2_guard_act_0" not in session_service._mem_locks
    finally:
        session_service._mem_fail_counts.clear()
        session_service._mem_fail_counts.update(orig_fails)
        session_service._mem_locks.clear()
        session_service._mem_locks.update(orig_locks)
