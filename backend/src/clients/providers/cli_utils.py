"""Sanctioned CLI helpers for Google Antigravity (`agy`) and ChatGPT (`codex`) accounts."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

# Curated fallback model catalogs for CLI account modes
ANTIGRAVITY_ACCOUNT_MODELS: list[str] = [
    "gemini-4-neon-high",
    "gemini-4-neon-xhigh",
    "gemini-4-neon-medium",
    "gemini-4-neon-low",
    "gemini-4-carbon-high",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-low",
    "gemini-helium-high",
    "gemini-helium-xhigh",
    "gemini-helium-medium",
    "gemini-helium-low",
    "gemini-4-hydrogen-high",
    "gemini-4-hydrogen-xhigh",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-low",
    "gemini-pro-orchestrator-neon",
    "gemini-pro-orchestrator",
    "claude-sonnet-5-5-high",
    "claude-sonnet-5-5-medium",
    "claude-sonnet-5-5-low",
    "claude-opus-5-5-high",
    "claude-opus-5-5-medium",
    "claude-opus-5-5-low",
]

CHATGPT_ACCOUNT_MODELS: list[str] = [
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "gpt-6.1-sol",
    "gpt-6.1-terra",
    "gpt-6-astra",
    "gpt-6-sol",
    "gpt-6-luna",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-5.6-luna",
]

_EXCLUDED_CODEX_SLUGS = {
    "codex-auto-review",
    "gpt-reserve",
}


def _subprocess_creation_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def find_agy_binary(custom_path: str = "") -> str | None:
    """Locate the official Google Antigravity CLI (`agy`) binary."""
    custom = (custom_path or "").strip()
    if custom:
        p = Path(custom).expanduser()
        if p.is_file():
            return str(p)
        resolved = shutil.which(custom)
        if resolved:
            return resolved

    for candidate in ("agy.exe", "agy"):
        found = shutil.which(candidate)
        if found:
            return found

    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        win_default = Path(local_app) / "agy" / "bin" / "agy.exe"
        if win_default.is_file():
            return str(win_default)
    else:
        for extra in (
            Path.home() / ".local" / "bin" / "agy",
            Path("/usr/local/bin/agy"),
        ):
            if extra.is_file():
                return str(extra)
    return None


def find_codex_binary(custom_path: str = "") -> str | None:
    """Locate the official OpenAI Codex CLI (`codex`) binary (preferring .exe/.cmd on Windows)."""
    custom = (custom_path or "").strip()
    if custom:
        p = Path(custom).expanduser()
        if p.is_file():
            return str(p)
        resolved = shutil.which(custom)
        if resolved:
            return resolved

    candidates = ("codex.exe", "codex.cmd", "codex") if sys.platform == "win32" else ("codex",)
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            if sys.platform == "win32" and found.lower().endswith(".ps1"):
                cmd_sibling = Path(found).with_suffix(".cmd")
                if cmd_sibling.is_file():
                    return str(cmd_sibling)
                exe_sibling = Path(found).with_suffix(".exe")
                if exe_sibling.is_file():
                    return str(exe_sibling)
            return found

    if sys.platform == "win32":
        for extra in (
            Path.home() / "scoop" / "apps" / "nodejs-lts" / "current" / "bin" / "codex.cmd",
            Path.home() / "AppData" / "Roaming" / "npm" / "codex.cmd",
        ):
            if extra.is_file():
                return str(extra)
    return None


def build_cli_argv(binary: str, args: list[str]) -> list[str]:
    """Build safe argv list for `subprocess.run(..., shell=False)` across Windows/POSIX."""
    if sys.platform == "win32" and binary.lower().endswith((".cmd", ".bat")):
        return ["cmd.exe", "/c", binary, *args]
    if sys.platform == "win32" and binary.lower().endswith(".ps1"):
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            binary,
            *args,
        ]
    return [binary, *args]


def run_cli_subprocess(
    binary: str,
    args: list[str],
    *,
    stdin_text: str | None = None,
    timeout_sec: int = 300,
    cwd: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a CLI binary safely without flashing a console window."""
    argv = build_cli_argv(binary, args)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("NO_COLOR", "1")
    return subprocess.run(
        argv,
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        creationflags=_subprocess_creation_flags(),
    )


def _enforce_strict_schema_recursive(node: Any) -> Any:
    """Fallback recursive strict JSON Schema normalizer for OpenAI `--output-schema`."""
    if not isinstance(node, dict):
        return node
    out = dict(node)

    if "$defs" in out and isinstance(out["$defs"], dict):
        out["$defs"] = {
            k: _enforce_strict_schema_recursive(v) for k, v in out["$defs"].items()
        }
    if "definitions" in out and isinstance(out["definitions"], dict):
        out["definitions"] = {
            k: _enforce_strict_schema_recursive(v) for k, v in out["definitions"].items()
        }

    if out.get("type") == "object" or "properties" in out:
        props = out.get("properties")
        if isinstance(props, dict):
            out["properties"] = {
                k: _enforce_strict_schema_recursive(v) for k, v in props.items()
            }
            out["required"] = list(props.keys())
        out["additionalProperties"] = False

    if "prefixItems" in out:
        raw_prefix = out.pop("prefixItems")
        if "items" not in out or not isinstance(out.get("items"), dict):
            normalized_prefix = [
                _enforce_strict_schema_recursive(elem)
                for elem in (raw_prefix if isinstance(raw_prefix, list) else [])
                if isinstance(elem, dict)
            ]
            out["items"] = normalized_prefix[0] if normalized_prefix else {"type": "string"}
    elif "items" in out:
        out["items"] = _enforce_strict_schema_recursive(out["items"])
    if out.get("type") == "array" and not isinstance(out.get("items"), dict):
        out["items"] = {"type": "string"}
    for comb in ("anyOf", "oneOf", "allOf"):
        if comb in out and isinstance(out[comb], list):
            out[comb] = [_enforce_strict_schema_recursive(x) for x in out[comb]]
    return out


def _normalize_gemini_schema_node(
    node: Any,
    defs: dict[str, Any],
    *,
    resolving_refs: frozenset[str] = frozenset(),
) -> Any:
    """Recursively normalize Pydantic v2 JSON Schema for Antigravity (`agy`) / Gemini API.

    Resolves local `$ref` definitions, converts JSON Schema 2020-12 `prefixItems`
    (emitted for `tuple[...]`) into `items`, ensures every `array` declares `items`,
    and converts single-value `const` into `enum`.
    """
    if isinstance(node, list):
        return [
            _normalize_gemini_schema_node(item, defs, resolving_refs=resolving_refs)
            for item in node
        ]
    if not isinstance(node, dict):
        return node

    ref = node.get("$ref")
    if isinstance(ref, str):
        ref_name = ""
        if ref.startswith("#/$defs/"):
            ref_name = ref.removeprefix("#/$defs/")
        elif ref.startswith("#/definitions/"):
            ref_name = ref.removeprefix("#/definitions/")
        if ref_name and ref_name in defs and ref_name not in resolving_refs:
            target = defs[ref_name]
            if isinstance(target, dict):
                merged = dict(target)
                for k, v in node.items():
                    if k != "$ref":
                        merged[k] = v
                return _normalize_gemini_schema_node(
                    merged,
                    defs,
                    resolving_refs=resolving_refs | {ref_name},
                )

    out: dict[str, Any] = {}
    for k, v in node.items():
        if k in ("$defs", "definitions", "$schema", "additionalItems"):
            continue
        out[k] = v

    if "const" in out:
        const_val = out.pop("const")
        out["enum"] = [const_val]
        if "type" not in out:
            if isinstance(const_val, bool):
                out["type"] = "boolean"
            elif isinstance(const_val, int):
                out["type"] = "integer"
            elif isinstance(const_val, float):
                out["type"] = "number"
            elif isinstance(const_val, str):
                out["type"] = "string"

    if isinstance(out.get("properties"), dict):
        out["properties"] = {
            k: _normalize_gemini_schema_node(v, defs, resolving_refs=resolving_refs)
            for k, v in out["properties"].items()
        }
    if isinstance(out.get("additionalProperties"), dict):
        out["additionalProperties"] = _normalize_gemini_schema_node(
            out["additionalProperties"], defs, resolving_refs=resolving_refs
        )

    def _collapse_tuple_items(items_list: list[Any]) -> dict[str, Any]:
        normalized_elems = [
            _normalize_gemini_schema_node(elem, defs, resolving_refs=resolving_refs)
            for elem in items_list
            if isinstance(elem, dict)
        ]
        unique_items: list[dict[str, Any]] = []
        seen_sigs: set[str] = set()
        for elem in normalized_elems:
            sig = json.dumps(elem, sort_keys=True, ensure_ascii=False)
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                unique_items.append(elem)
        if len(unique_items) == 1:
            return unique_items[0]
        if len(unique_items) > 1:
            return {"anyOf": unique_items}
        return {"type": "string"}

    if "prefixItems" in out:
        raw_prefix = out.pop("prefixItems")
        if "items" not in out or not isinstance(out.get("items"), dict):
            out["items"] = _collapse_tuple_items(
                raw_prefix if isinstance(raw_prefix, list) else []
            )
    elif "items" in out:
        if isinstance(out["items"], dict):
            out["items"] = _normalize_gemini_schema_node(
                out["items"], defs, resolving_refs=resolving_refs
            )
        elif isinstance(out["items"], list):
            out["items"] = _collapse_tuple_items(out["items"])

    if out.get("type") == "array" and not isinstance(out.get("items"), dict):
        out["items"] = {"type": "string"}

    for comb in ("anyOf", "oneOf", "allOf"):
        if comb in out and isinstance(out[comb], list):
            out[comb] = [
                _normalize_gemini_schema_node(x, defs, resolving_refs=resolving_refs)
                for x in out[comb]
            ]

    return out


def build_antigravity_json_schema(response_model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic v2 model into a JSON Schema compatible with Antigravity (`agy`) CLI."""
    raw = response_model.model_json_schema()
    defs: dict[str, Any] = {}
    if isinstance(raw.get("$defs"), dict):
        defs.update(raw["$defs"])
    if isinstance(raw.get("definitions"), dict):
        defs.update(raw["definitions"])
    normalized = _normalize_gemini_schema_node(raw, defs)
    return normalized if isinstance(normalized, dict) else raw


def build_strict_json_schema(response_model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic v2 model into a strict JSON Schema compatible with OpenAI/Codex CLI."""
    try:
        from openai.lib._pydantic import to_strict_json_schema  # type: ignore[attr-defined]

        schema = to_strict_json_schema(response_model)
        if isinstance(schema, dict):
            # The SDK leaves Pydantic tuple schemas as prefixItems without items.
            # Codex requires items on every array, including on this SDK path.
            return _enforce_strict_schema_recursive(schema)
    except Exception:
        pass
    return _enforce_strict_schema_recursive(response_model.model_json_schema())


def extract_json_object_text(raw: str) -> str:
    """Extract a JSON object/array string from raw model text (handling markdown fences)."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "{}"

    # Try fenced ```json ... ``` blocks (prefer the last valid block)
    fence_matches = re.findall(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    for block in reversed(fence_matches):
        candidate = block.strip()
        if candidate.startswith(("{", "[")):
            try:
                json.loads(candidate)
                return candidate
            except Exception:
                continue

    # Try direct parse
    try:
        json.loads(cleaned)
        return cleaned
    except Exception:
        pass

    # Find outermost {...}
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidate = cleaned[first_brace : last_brace + 1]
        try:
            json.loads(candidate)
            return candidate
        except Exception:
            pass

    return cleaned


def _summarize_agy_usage(usage_json_text: str) -> str:
    """Parse `agy usage --json` into a concise Vietnamese quota summary."""
    try:
        payload = json.loads(usage_json_text)
    except Exception:
        return ""

    groups = (
        payload.get("command", {}).get("data", {}).get("groups", [])
        if isinstance(payload, dict)
        else []
    )
    parts: list[str] = []
    for grp in groups:
        if not isinstance(grp, dict):
            continue
        gname = str(grp.get("name", "")).strip()
        short_name = "Gemini" if "gemini" in gname.lower() else "3P"
        buckets = grp.get("buckets") or []
        b_parts: list[str] = []
        for b in buckets:
            if not isinstance(b, dict):
                continue
            win = str(b.get("window", "")).strip()
            frac = b.get("remaining_fraction")
            if isinstance(frac, (int, float)):
                pct = int(round(float(frac) * 100))
                b_parts.append(f"{win}: {pct}%")
        if b_parts:
            parts.append(f"{short_name} ({', '.join(b_parts)})")
    return " · ".join(parts)


def check_agy_account(
    custom_path: str = "", *, include_usage: bool = False
) -> dict[str, Any]:
    """Inspect Google Antigravity CLI (`agy`) availability, signed-in account, and optional quota."""
    binary = find_agy_binary(custom_path)
    if not binary:
        return {
            "cli_available": False,
            "cli_path": "",
            "connected": False,
            "account_label": "",
            "quota_summary": "",
            "detail": "Không tìm thấy Antigravity CLI (`agy`). Hãy cài đặt Antigravity CLI trước.",
        }

    try:
        proc = run_cli_subprocess(binary, ["login", "--status"], timeout_sec=15)
    except Exception as exc:
        return {
            "cli_available": True,
            "cli_path": binary,
            "connected": False,
            "account_label": "",
            "quota_summary": "",
            "detail": f"Lỗi kiểm tra đăng nhập Antigravity CLI: {exc}",
        }

    combined = f"{proc.stdout}\n{proc.stderr}".strip()
    connected = proc.returncode == 0 and ("signed in" in combined.lower() or "@" in combined)
    account_label = ""
    if connected:
        first_line = next((ln.strip() for ln in combined.splitlines() if ln.strip()), "")
        account_label = re.sub(r"^signed in as\s+", "", first_line, flags=re.IGNORECASE).strip()

    quota_summary = ""
    if connected and include_usage:
        try:
            u_proc = run_cli_subprocess(binary, ["usage", "--json"], timeout_sec=20)
            if u_proc.returncode == 0 and u_proc.stdout.strip():
                quota_summary = _summarize_agy_usage(u_proc.stdout.strip())
        except Exception:
            quota_summary = ""

    detail = (
        f"Đã đăng nhập Antigravity: {account_label}"
        + (f" | Quota: {quota_summary}" if quota_summary else "")
        if connected
        else (combined or "Chưa đăng nhập Antigravity. Hãy chạy `agy login`.")
    )
    return {
        "cli_available": True,
        "cli_path": binary,
        "connected": connected,
        "account_label": account_label,
        "quota_summary": quota_summary,
        "detail": detail,
    }


def list_agy_models(custom_path: str = "") -> list[str]:
    """Fetch live available model slugs from `agy models`."""
    binary = find_agy_binary(custom_path)
    if not binary:
        return []
    proc = run_cli_subprocess(binary, ["models"], timeout_sec=25)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "agy models failed").strip())

    models: list[str] = []
    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("fetching "):
            continue
        if "\t" in line:
            slug = line.split("\t", 1)[0].strip()
        else:
            slug = line.split()[0].strip()
        if slug and re.match(r"^[a-zA-Z0-9][a-zA-Z0-9._-]+$", slug):
            if slug not in models:
                models.append(slug)
    return models


def read_codex_default_model() -> str:
    """Read default model from `~/.codex/config.toml` if present."""
    cfg_path = Path.home() / ".codex" / "config.toml"
    if not cfg_path.is_file():
        return ""
    try:
        data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        model = data.get("model")
        return str(model).strip() if isinstance(model, str) else ""
    except Exception:
        return ""


def list_codex_account_models() -> list[str]:
    """Read live cached ChatGPT Codex models from `~/.codex/models_cache.json` + config default."""
    models: list[str] = []
    default_m = read_codex_default_model()

    cache_path = Path.home() / ".codex" / "models_cache.json"
    if cache_path.is_file():
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            items = raw.get("models", []) if isinstance(raw, dict) else []
            for item in items:
                if not isinstance(item, dict):
                    continue
                slug = str(item.get("slug", "")).strip()
                if not slug or slug in _EXCLUDED_CODEX_SLUGS:
                    continue
                if slug not in models:
                    models.append(slug)
        except Exception:
            pass

    if default_m and default_m not in _EXCLUDED_CODEX_SLUGS:
        if default_m in models:
            models.remove(default_m)
        models.insert(0, default_m)

    if not models:
        return list(CHATGPT_ACCOUNT_MODELS)
    return models


def check_codex_account(custom_path: str = "") -> dict[str, Any]:
    """Inspect OpenAI Codex CLI (`codex`) availability and ChatGPT login status."""
    binary = find_codex_binary(custom_path)
    if not binary:
        return {
            "cli_available": False,
            "cli_path": "",
            "connected": False,
            "account_label": "",
            "quota_summary": "",
            "detail": "Không tìm thấy Codex CLI (`codex`). Cài bằng: npm install -g @openai/codex",
        }

    try:
        proc = run_cli_subprocess(binary, ["login", "status"], timeout_sec=15)
    except Exception as exc:
        return {
            "cli_available": True,
            "cli_path": binary,
            "connected": False,
            "account_label": "",
            "quota_summary": "",
            "detail": f"Lỗi kiểm tra đăng nhập Codex CLI: {exc}",
        }

    combined = f"{proc.stdout}\n{proc.stderr}".strip()
    lower = combined.lower()
    connected = proc.returncode == 0 and "logged in" in lower
    account_label = ""
    if connected:
        if "chatgpt" in lower:
            account_label = "ChatGPT Account (Codex CLI)"
        else:
            first_line = next((ln.strip() for ln in combined.splitlines() if ln.strip()), "")
            account_label = first_line or "OpenAI Codex CLI"

    default_model = read_codex_default_model()
    quota_summary = f"Model mặc định: {default_model}" if default_model else ""
    detail = (
        f"Đã đăng nhập {account_label}"
        + (f" ({quota_summary})" if quota_summary else "")
        if connected
        else (combined or "Chưa đăng nhập ChatGPT trên Codex CLI. Hãy chạy `codex login`.")
    )
    return {
        "cli_available": True,
        "cli_path": binary,
        "connected": connected,
        "account_label": account_label,
        "quota_summary": quota_summary,
        "detail": detail,
    }


def launch_cli_login(
    provider: Literal["gemini", "codex"], custom_path: str = ""
) -> dict[str, Any]:
    """Trigger the official interactive browser OAuth login (`agy login` or `codex login`)."""
    if provider == "gemini":
        binary = find_agy_binary(custom_path)
        if not binary:
            return {
                "started": False,
                "command": "agy login",
                "message": "Không tìm thấy Antigravity CLI (`agy`) trên máy.",
            }
        argv = build_cli_argv(binary, ["login"])
        cmd_label = "agy login"
    else:
        binary = find_codex_binary(custom_path)
        if not binary:
            return {
                "started": False,
                "command": "codex login",
                "message": "Không tìm thấy Codex CLI (`codex`) trên máy.",
            }
        argv = build_cli_argv(binary, ["login"])
        cmd_label = "codex login"

    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_subprocess_creation_flags(),
        )
        return {
            "started": True,
            "command": cmd_label,
            "message": (
                f"Đã khởi chạy `{cmd_label}` — vui lòng hoàn tất đăng nhập trên trình duyệt vừa mở, "
                "sau đó bấm 'Test kết nối'."
            ),
        }
    except Exception as exc:
        return {
            "started": False,
            "command": cmd_label,
            "message": f"Không thể mở luồng đăng nhập `{cmd_label}`: {exc}",
        }
