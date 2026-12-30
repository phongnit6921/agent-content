"""Symmetric encryption helpers for per-project credentials isolation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class CredentialCipher:
    """Encrypts and decrypts per-project credential dictionaries using Fernet."""

    def __init__(self, key: str | None = None, key_file: Path | None = None) -> None:
        raw_key = self._resolve_key(key=key, key_file=key_file)
        self._fernet = Fernet(raw_key)

    @staticmethod
    def _resolve_key(key: str | None, key_file: Path | None) -> bytes:
        if key and key.strip():
            return key.strip().encode("utf-8")
        if key_file is not None:
            key_file.parent.mkdir(parents=True, exist_ok=True)
            if key_file.exists():
                return key_file.read_text(encoding="utf-8").strip().encode("utf-8")
            generated = Fernet.generate_key()
            key_file.write_text(generated.decode("utf-8"), encoding="utf-8")
            return generated
        return Fernet.generate_key()

    def encrypt_dict(self, payload: dict[str, Any]) -> str:
        if not payload:
            return ""
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return self._fernet.encrypt(raw).decode("utf-8")

    def decrypt_dict(self, token: str | None) -> dict[str, Any]:
        if not token:
            return {}
        try:
            decrypted = self._fernet.decrypt(token.encode("utf-8"))
        except InvalidToken as exc:
            raise ValueError(
                "Unable to decrypt project credentials (check CREDENTIALS_ENCRYPTION_KEY)."
            ) from exc
        data = json.loads(decrypted.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    @staticmethod
    def mask_secrets(payload: dict[str, Any]) -> dict[str, str]:
        """Return a display-safe masked representation of credential fields."""
        masked: dict[str, str] = {}
        for k, v in payload.items():
            s = str(v) if v is not None else ""
            if not s:
                masked[k] = ""
            elif len(s) <= 4:
                masked[k] = "****"
            else:
                masked[k] = f"{s[:2]}***{s[-2:]}"
        return masked
