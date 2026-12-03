"""API keys for using Xyro from other apps.

A key is `xyro_` + 32 URL-safe characters. It's shown once when created; only its sha256 hash is
stored (in <workspace>/.xyro/api-keys.json, which Xyro's own tools can't touch). Each key has an
approval policy: deny (default), ask, or trusted.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import uuid
from pathlib import Path

POLICIES = ("deny", "ask", "trusted")


def _hash(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


class KeyStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, keys: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keys, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    @staticmethod
    def _public(k: dict) -> dict:
        return {x: v for x, v in k.items() if x != "hash"}

    def create(self, name: str, policy: str = "deny") -> tuple[dict, str]:
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        plain = "xyro_" + secrets.token_urlsafe(24)[:32]
        rec = {"id": uuid.uuid4().hex[:8], "name": (name or "key").strip()[:60], "prefix": plain[:9],
               "hash": _hash(plain), "policy": policy, "created": time.time(), "last_used": None}
        with self._lock:
            keys = self._load()
            keys.append(rec)
            self._save(keys)
        return self._public(rec), plain

    def list(self) -> list[dict]:
        return [self._public(k) for k in self._load()]

    def revoke(self, key_id: str) -> bool:
        with self._lock:
            keys = self._load()
            kept = [k for k in keys if k.get("id") != key_id]
            if len(kept) == len(keys):
                return False
            self._save(kept)
            return True

    def set_policy(self, key_id: str, policy: str) -> bool:
        if policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        with self._lock:
            keys = self._load()
            for k in keys:
                if k.get("id") == key_id:
                    k["policy"] = policy
                    self._save(keys)
                    return True
        return False

    def get(self, key_id: str) -> dict | None:
        """A key's current record (None once revoked)."""
        return next((self._public(k) for k in self._load() if k.get("id") == key_id), None)

    def verify(self, plain: str | None) -> dict | None:
        """The key's record if `plain` is a live key, else None. Compared in constant time."""
        if not plain or not plain.startswith("xyro_") or len(plain) != 37:
            return None
        h = _hash(plain)
        with self._lock:
            keys = self._load()
            for k in keys:
                if hmac.compare_digest(k.get("hash", ""), h):
                    k["last_used"] = time.time()
                    self._save(keys)
                    return self._public(k)
        return None
