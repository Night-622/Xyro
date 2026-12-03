"""Personality: each model's chosen name and character, moods, and the Settings switch."""
import asyncio
from pathlib import Path

import pytest

from xyro import personality as P
from xyro.config import Config, ModelSpec

PERSONA = """---
name: Nyx
command: nyx
moods: Sullen and quiet, Playfully defiant
first_words: Ugh, finally.
---

You are a grumpy little spirit.

## What makes you sulk
Being ignored.

## When you would refuse
When it's beneath you.
"""


def make_cfg(tmp_path) -> Config:
    cfg = Config(workspace=tmp_path / "ws")
    (cfg.workspace / ".xyro").mkdir(parents=True)
    for mid, disp, cmd in (("xyro-nano", "Xyro Nano", "/nano"), ("xyro", "Xyro", "/xyro")):
        cfg.models[mid] = ModelSpec(id=mid, display=disp, command=cmd, file=tmp_path / "x", kind="moe",
                                    role="", ctx=4096)
    return cfg


@pytest.fixture
def personas(tmp_path, monkeypatch):
    folder = tmp_path / "personalities"
    folder.mkdir()
    (folder / "xyro-nano.md").write_text(PERSONA, encoding="utf-8")
    monkeypatch.setattr(P, "PERSONA_DIR", folder)
    return folder


# --- Task 1: files, settings, names ---------------------------------------------------------------
def test_load_personas_parses_a_file(personas):
    p = P.load_personas(personas)["xyro-nano"]
    assert p["name"] == "Nyx" and p["command"] == "nyx"
    assert p["moods"] == ["Sullen and quiet", "Playfully defiant"]
    assert p["first_words"] == "Ugh, finally."
    assert p["personality"].startswith("You are a grumpy little spirit.")
    assert "Being ignored." in p["personality"] and "beneath you" in p["personality"]


def test_broken_persona_files_are_skipped(personas):
    (personas / "xyro.md").write_text("no frontmatter here", encoding="utf-8")
    (personas / "xyro-pro.md").write_text("---\nname: \ncommand: x\n---\nbody", encoding="utf-8")
    (personas / "xyro-max.md").write_text("---\nname: Vesper\ncommand: vesper\n---\n", encoding="utf-8")  # no body
    assert set(P.load_personas(personas)) == {"xyro-nano"}


def test_settings_default_on_and_survive_a_corrupt_file(tmp_path):
    cfg = make_cfg(tmp_path)
    assert P.settings(cfg)["personality"] is True and P.enabled(cfg)
    (cfg.workspace / ".xyro" / "settings.json").write_text("{not json", encoding="utf-8")
    assert P.enabled(cfg)
    P.save_settings(cfg, {"personality": False})
    assert not P.enabled(cfg)


def test_apply_renames_and_off_restores(tmp_path, personas):
    cfg = make_cfg(tmp_path)
    P.apply(cfg)
    assert cfg.models["xyro-nano"].display == "Nyx" and cfg.models["xyro-nano"].command == "/nyx"
    assert cfg.models["xyro"].display == "Xyro"                     # no persona: unchanged
    assert P.persona(cfg, "xyro-nano")["name"] == "Nyx" and P.persona(cfg, "xyro") is None
    P.save_settings(cfg, {"personality": False})
    P.apply(cfg)
    assert cfg.models["xyro-nano"].display == "Xyro Nano" and cfg.models["xyro-nano"].command == "/nano"
    assert P.persona(cfg, "xyro-nano") is None
    P.save_settings(cfg, {"personality": True})
    P.apply(cfg)
    assert cfg.models["xyro-nano"].display == "Nyx"


def test_a_clashing_command_keeps_the_old_one(tmp_path, personas):
    (personas / "xyro.md").write_text(PERSONA.replace("name: Nyx", "name: Plan").replace("command: nyx",
                                      "command: plan"), encoding="utf-8")
    cfg = make_cfg(tmp_path)
    P.apply(cfg)
    assert cfg.models["xyro"].display == "Plan" and cfg.models["xyro"].command == "/xyro"   # /plan is taken


def test_the_shipped_personas_load():
    got = P.load_personas()
    assert {"xyro-nano", "xyro", "xyro-pro", "xyro-max"} <= set(got)
    assert len({p["command"] for p in got.values()}) == len(got)


# --- Task 2: prompt, feel, carried-over mood ---------------------------------------------------------
def test_prompt_has_the_persona_when_on_and_not_when_off(tmp_path, personas):
    from xyro.prompt import build_messages
    cfg = make_cfg(tmp_path)
    P.apply(cfg)
    session = {"messages": [{"role": "user", "content": "hi"}]}
    system = build_messages(cfg, "xyro-nano", session)[0]["content"]
    assert system.startswith("You are Nyx") and "grumpy little spirit" in system
    assert "never claim" in system.lower()                       # honest even when moody
    helper = build_messages(cfg, "xyro-nano", {**session, "agent": {"name": "explore", "body": "Look."}})
    assert "grumpy little spirit" not in helper[0]["content"]    # subagents stay plain workers
    P.save_settings(cfg, {"personality": False})
    P.apply(cfg)
    system = build_messages(cfg, "xyro-nano", session)[0]["content"]
    assert system.startswith("You are Xyro Nano") and "grumpy" not in system


def test_feel_is_offered_only_with_personality_and_never_to_helpers():
    from xyro.tools import tools_for
    names = lambda **k: {t.name for t in tools_for(False, False, **k)}
    assert "feel" in names(personality=True)
    assert "feel" not in names(personality=False)
    assert "feel" not in names(personality=True, helper=True)
    assert "feel" in {t.name for t in tools_for(False, True, personality=True)}   # allowed while planning


def test_feel_saves_and_shows_the_mood(tmp_path, personas):
    from xyro.tools import system
    from xyro.tools.base import ToolContext
    cfg = make_cfg(tmp_path)
    P.apply(cfg)
    events = []

    async def approve(*a): return True
    async def emit(ev): events.append(ev)
    ctx = ToolContext(cfg=cfg, session={}, approve=approve, emit=emit, model_id="xyro-nano")
    r = asyncio.run(system.feel(ctx, "sulking\nhard " + "x" * 3000, "you ignored me"))
    assert not r.is_error
    saved = P.last_mood(cfg, "xyro-nano")
    assert saved["mood"].startswith("sulking hard") and len(saved["mood"]) <= 200 and "\n" not in saved["mood"]
    assert saved["why"] == "you ignored me"
    assert events[-1]["type"] == "mood" and events[-1]["model"] == "Nyx" and events[-1]["why"] == "you ignored me"


def test_a_new_chat_remembers_how_the_model_felt_last_time(tmp_path, personas):
    from xyro.prompt import build_messages
    cfg = make_cfg(tmp_path)
    P.apply(cfg)
    P.save_mood(cfg, "xyro-nano", "sulking", "you ignored me")
    session = {"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hmph"},
                            {"role": "user", "content": "sorry"}], "context": "[Context]\n"}
    P.start_chat_mood(cfg, "xyro-nano", session)
    msgs = build_messages(cfg, "xyro-nano", session)
    assert "sulking" in msgs[1]["content"] and "you ignored me" in msgs[1]["content"]
    assert "sulking" not in msgs[3]["content"]
    P.save_mood(cfg, "xyro-nano", "happy", "")                     # a later mood doesn't rewrite this chat
    P.start_chat_mood(cfg, "xyro-nano", session)
    assert "sulking" in build_messages(cfg, "xyro-nano", session)[1]["content"]
    P.save_settings(cfg, {"personality": False})
    fresh = {"messages": [{"role": "user", "content": "hi"}]}
    P.start_chat_mood(cfg, "xyro-nano", fresh)
    assert "mood_note" not in fresh


# --- Task 3: settings API ------------------------------------------------------------------------------
def test_settings_api_toggles_names(tmp_path, personas, monkeypatch):
    from fastapi.testclient import TestClient
    import xyro.server as srv
    monkeypatch.setattr(srv.CFG, "workspace", tmp_path / "ws")
    (tmp_path / "ws" / ".xyro").mkdir(parents=True)
    P.apply(srv.CFG)
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    h = {"x-xyro-token": srv.TOKEN}
    assert c.get("/api/settings").status_code == 403
    assert c.post("/api/settings", json={"personality": False}).status_code == 403
    assert c.get("/api/settings", headers=h).json() == {"personality": True}
    nano = lambda: next(m for m in c.get("/api/models").json()["models"] if m["id"] == "xyro-nano")
    assert nano()["display"] == "Nyx" and nano()["command"] == "/nyx" and nano()["greeting"] == "Ugh, finally."
    assert c.post("/api/settings", headers=h, json={"personality": False}).json() == {"personality": False}
    assert nano()["display"] == "Xyro Nano" and nano()["command"] == "/nano" and nano()["greeting"] == ""
    try:
        c.post("/api/settings", headers=h, json={"personality": True})
        assert nano()["display"] == "Nyx"
    finally:                                      # leave the shared site config with its plain names
        P.save_settings(srv.CFG, {"personality": False})
        P.apply(srv.CFG)
