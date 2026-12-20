from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from app.services.kb_bundle import import_skill_bundle
from app.services.kb_compiler import lint_wiki
from app.services.kb_file_parser import parse_skill_md_frontmatter
from app.services.kb_store import _repo_get_kb_by_slug, _repo_get_skill_by_kb, _repo_update_skill

logger = logging.getLogger(__name__)

BUILTIN_SKILLS_DIR = Path(__file__).resolve().parent.parent / "data" / "skills"
BUILTIN_OWNER_SCOPE = "system:builtin"


def _collect_skill_dir_entries(skill_dir: Path) -> list[tuple[str, bytes]]:
    """按确定性相对路径顺序收集内置 Skill 目录下的所有非隐藏文件。"""
    entries: list[tuple[str, bytes]] = []
    for path in sorted(skill_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(skill_dir).parts
        if any(part.startswith(".") or part in {"__pycache__", ".git"} for part in rel_parts):
            continue
        rel_posix = path.relative_to(skill_dir).as_posix()
        entries.append((rel_posix, path.read_bytes()))
    return entries


def _resolve_pack_slug(skill_dir: Path) -> str:
    skill_md_path = skill_dir / "SKILL.md"
    if skill_md_path.is_file():
        fm, _ = parse_skill_md_frontmatter(skill_md_path.read_text(encoding="utf-8", errors="replace"))
        candidate = str(fm.get("kb_slug") or fm.get("slug") or "").strip()
        if candidate:
            return candidate

    manifest_path = skill_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(manifest, dict):
                kb_meta = manifest.get("kb") if isinstance(manifest.get("kb"), dict) else {}
                sk_meta = manifest.get("skill") if isinstance(manifest.get("skill"), dict) else {}
                candidate = str(kb_meta.get("slug") or sk_meta.get("slug") or "").strip()
                if candidate:
                    return candidate
        except (json.JSONDecodeError, OSError):
            pass

    return skill_dir.name.strip()


async def ensure_builtin_skills() -> list[dict[str, Any]]:
    """幂等初始化随代码仓库发布的内置 LLM Wiki + Skill 包。"""
    if not BUILTIN_SKILLS_DIR.is_dir():
        return []

    results: list[dict[str, Any]] = []
    for skill_dir in sorted(BUILTIN_SKILLS_DIR.iterdir()):
        if not skill_dir.is_dir() or skill_dir.name.startswith("."):
            continue
        if not (skill_dir / "SKILL.md").is_file():
            continue

        target_slug = _resolve_pack_slug(skill_dir)
        try:
            existing = await _repo_get_kb_by_slug(target_slug)
            if existing is not None:
                kb_id = int(existing["id"])
                bundled_skill_md = (skill_dir / "SKILL.md").read_text(
                    encoding="utf-8", errors="replace"
                ).strip()
                existing_skill = await _repo_get_skill_by_kb(kb_id)
                if (
                    existing_skill is not None
                    and bundled_skill_md
                    and (existing_skill.get("skill_md") or "").strip() != bundled_skill_md
                ):
                    await _repo_update_skill(
                        int(existing_skill["id"]),
                        {"skill_md": bundled_skill_md},
                    )
                results.append(
                    {
                        "slug": target_slug,
                        "kb_id": kb_id,
                        "status": "exists",
                    }
                )
                continue

            entries = _collect_skill_dir_entries(skill_dir)
            imported = await import_skill_bundle(
                owner_scope=BUILTIN_OWNER_SCOPE,
                role="super_admin",
                file_entries=entries,
                override_visibility="public",
                auto_compile=False,
                use_llm=False,
            )
            kb_id = int(imported["kb"]["id"])
            lint_report = await lint_wiki(
                kb_id,
                owner_scope=BUILTIN_OWNER_SCOPE,
                role="super_admin",
            )
            skill = imported.get("skill") or {}
            logger.info(
                "Seeded built-in LLM Wiki Skill %s (kb_id=%s, skill_id=%s, pages=%s, raw=%s, lint=%s)",
                target_slug,
                kb_id,
                skill.get("id"),
                imported.get("imported_wiki"),
                imported.get("imported_raw"),
                lint_report.get("score"),
            )
            results.append(
                {
                    "slug": target_slug,
                    "kb_id": kb_id,
                    "skill_id": skill.get("id"),
                    "status": "seeded",
                    "lint_score": lint_report.get("score"),
                    "imported_wiki": imported.get("imported_wiki"),
                    "imported_raw": imported.get("imported_raw"),
                }
            )
        except Exception as exc:
            logger.exception("Failed to seed built-in Skill %s: %s", target_slug, exc)
            results.append({"slug": target_slug, "status": "error", "error": str(exc)})

    return results
