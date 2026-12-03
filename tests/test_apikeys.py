"""API keys: shown once, stored only as hashes, revocable."""
import json

import pytest

from xyro.apikeys import KeyStore


def test_create_shows_key_once_and_stores_hash(tmp_path):
    ks = KeyStore(tmp_path / "keys.json")
    rec, plain = ks.create("Roblox plugin")
    assert plain.startswith("xyro_") and len(plain) == 5 + 32
    assert rec["name"] == "Roblox plugin" and rec["policy"] == "deny" and rec["prefix"] == plain[:9]
    stored = (tmp_path / "keys.json").read_text(encoding="utf-8")
    assert plain not in stored and "hash" not in rec
    assert all("hash" not in k for k in ks.list())


def test_verify_and_revoke(tmp_path):
    ks = KeyStore(tmp_path / "keys.json")
    rec, plain = ks.create("script", policy="ask")
    got = ks.verify(plain)
    assert got["id"] == rec["id"] and got["policy"] == "ask" and got["last_used"]
    assert ks.revoke(rec["id"]) is True
    assert ks.verify(plain) is None
    assert ks.revoke("nope") is False


def test_bad_policy_rejected(tmp_path):
    ks = KeyStore(tmp_path / "keys.json")
    with pytest.raises(ValueError):
        ks.create("x", policy="everything")
    rec, _ = ks.create("x")
    assert ks.set_policy(rec["id"], "trusted") and ks.list()[0]["policy"] == "trusted"
    with pytest.raises(ValueError):
        ks.set_policy(rec["id"], "root")


def test_wrong_key_is_none(tmp_path):
    ks = KeyStore(tmp_path / "keys.json")
    ks.create("a")
    for bad in ("", "xyro_", "xyro_" + "A" * 32, "Bearer something", None):
        assert ks.verify(bad) is None


def test_store_survives_reload(tmp_path):
    rec, plain = KeyStore(tmp_path / "keys.json").create("a")
    assert KeyStore(tmp_path / "keys.json").verify(plain)["id"] == rec["id"]
    assert json.loads((tmp_path / "keys.json").read_text(encoding="utf-8"))[0]["hash"]
