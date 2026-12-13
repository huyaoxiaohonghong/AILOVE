from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.models import Base
from app.services import kb_retriever, kb_store, kb_wiki_service, llm_conversation_store, session_service
from app.services.kb_file_parser import BundleFileEntry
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


@pytest.mark.asyncio
async def test_kb_retriever_uses_batched_kb_lookup_without_n_plus_one(
    monkeypatch: pytest.MonkeyPatch,
):
    owner_scope = "web:9903"
    created_kb_ids: list[int] = []
    try:
        specs = [
            ("烘焙甜点笔记", "戚风蛋糕与奶油打发技巧", ["戚风蛋糕技巧"]),
            ("专属暗号九九八一", "批量检索无N加一专用域", ["暗号青柠气泡水"]),
            ("露营装备清单", "天幕与睡袋选购要点", ["睡袋温标要点"]),
        ]
        for idx, (kb_title, kb_desc, trigs) in enumerate(specs, 1):
            kb = await kb_wiki_service.create_kb(
                name=kb_title,
                description=kb_desc,
                visibility="private",
                owner_scope=owner_scope,
            )
            kb_id = int(kb["id"])
            created_kb_ids.append(kb_id)
            if idx == 2:
                raw_bytes = (
                    "# 暗号青柠气泡水配方\n\n## 核心做法\n通过一次 IN 批量查询即可避免多知识库 N+1 延迟。\n"
                ).encode("utf-8")
                entry = BundleFileEntry(
                    rel_path="batch_guide.md",
                    filename="batch_guide.md",
                    mime_type="text/markdown",
                    raw_bytes=raw_bytes,
                    text=raw_bytes.decode("utf-8"),
                    sha256=hashlib.sha256(raw_bytes).hexdigest(),
                )
                await kb_wiki_service.upload_sources(
                    kb_id,
                    [entry],
                    owner_scope=owner_scope,
                    role="user",
                    auto_compile=True,
                    use_llm=False,
                )
            await kb_wiki_service.publish_skill(
                kb_id,
                owner_scope=owner_scope,
                role="user",
                name=f"技能 · {kb_title}",
                triggers=trigs,
                is_enabled=True,
            )

        async def _forbid_single_kb_lookup(*_args, **_kwargs):
            raise AssertionError("kb_retriever must use batched _repo_get_kbs_by_ids instead of _repo_get_kb")

        assert not hasattr(kb_retriever, "_repo_get_kb")
        monkeypatch.setattr(kb_store, "_repo_get_kb", _forbid_single_kb_lookup)

        skills = await kb_wiki_service.list_callable_skills(owner_scope=owner_scope, role="user")
        owned = [s for s in skills if s["kb_id"] in set(created_kb_ids)]
        assert len(owned) == 3
        expected_names = {title for title, _, _ in specs}
        assert all(s["is_owner"] is True and s["kb_name"] in expected_names for s in owned)

        blocks, invoked_meta = await kb_wiki_service.resolve_and_execute_skills(
            "请介绍一下暗号青柠气泡水",
            owner_scope=owner_scope,
            role="user",
            auto_match_skills=True,
        )
        assert len(blocks) == 1
        assert len(invoked_meta) == 1
        assert invoked_meta[0]["kb_id"] == created_kb_ids[1]
        assert invoked_meta[0]["citations"]
    finally:
        monkeypatch.undo()
        for kid in created_kb_ids:
            try:
                await kb_wiki_service.delete_kb(kid, owner_scope=owner_scope, role="user")
            except Exception:
                pass


def test_alembic_baseline_migration_offline_and_sqlite_roundtrip():
    backend_dir = Path(__file__).resolve().parents[1]
    buf = io.StringIO()
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    with contextlib.redirect_stdout(buf):
        command.upgrade(cfg, "head", sql=True)
    ddl_sql = buf.getvalue()

    expected_tables = set(Base.metadata.tables.keys())
    assert len(expected_tables) == 21
    for tbl in expected_tables:
        assert f"CREATE TABLE {tbl}" in ddl_sql

    mig_path = backend_dir / "alembic" / "versions" / "0001_initial_schema.py"
    spec = importlib.util.spec_from_file_location("alembic_0001_initial_schema", mig_path)
    assert spec is not None and spec.loader is not None
    mig_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig_mod)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        mc = MigrationContext.configure(conn)
        with Operations.context(mc):
            mig_mod.upgrade()
        tables_after_up = set(inspect(conn).get_table_names())
        assert expected_tables.issubset(tables_after_up)

        with Operations.context(mc):
            mig_mod.downgrade()
        tables_after_down = set(inspect(conn).get_table_names())
        assert len(tables_after_down & expected_tables) == 0
