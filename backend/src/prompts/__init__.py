"""Prompt file loader keeping all LLM prompts decoupled from stage code."""

from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt_template(filename: str) -> tuple[str, str]:
    """Load `[SYSTEM]` and `[USER]` prompt templates from `backend/src/prompts/{filename}`."""
    path = PROMPTS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")

    raw = path.read_text(encoding="utf-8")
    system_marker = "=== SYSTEM ==="
    user_marker = "=== USER ==="
    if system_marker in raw and user_marker in raw:
        after_sys = raw.split(system_marker, 1)[1]
        sys_part, user_part = after_sys.split(user_marker, 1)
        return sys_part.strip(), user_part.strip()
    return "", raw.strip()
