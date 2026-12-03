"""Subagents: agent types defined in Claude Code's Markdown format."""
import logging
from pathlib import Path

import pytest

from xyro import agents


def write(folder: Path, name: str, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{name}.md"
    f.write_text(text, encoding="utf-8")
    return f


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    own, claude = tmp_path / "agents", tmp_path / "claude-agents"
    monkeypatch.setattr(agents, "AGENTS_DIR", own)
    monkeypatch.setattr(agents, "CLAUDE_AGENTS_DIR", claude)
    return own, claude


# --- parsing --------------------------------------------------------------------
def test_parse_agent_reads_frontmatter_and_body(tmp_path):
    f = write(tmp_path, "finder", "---\nname: finder\ndescription: Finds things fast\n"
              "tools: read_file, glob_files ,search_files\nmodel: nano\n---\n\nYou find files.\n")
    a = agents.parse_agent(f)
    assert a["name"] == "finder" and a["description"] == "Finds things fast"
    assert a["tools"] == ["read_file", "glob_files", "search_files"]
    assert a["model"] == "nano" and a["body"].strip() == "You find files." and a["path"] == str(f)


def test_no_tools_line_or_empty_means_all_tools(tmp_path):
    a = agents.parse_agent(write(tmp_path, "a", "---\nname: a\ndescription: d\n---\nbody"))
    b = agents.parse_agent(write(tmp_path, "b", "---\nname: b\ndescription: d\ntools:\n---\nbody"))
    assert a["tools"] is None and b["tools"] is None
    assert a["model"] == "inherit"


def test_claude_tool_names_and_models_are_understood(tmp_path):
    a = agents.parse_agent(write(tmp_path, "c", "---\nname: c\ndescription: \"d\"\n"
                                 "tools: Read, Grep, Glob, WebFetch, SomethingNew\nmodel: sonnet\n---\nbody"))
    assert {"read_file", "search_files", "glob_files", "web_fetch", "SomethingNew"} <= set(a["tools"])
    assert a["model"] == "inherit"   # Claude's model names mean "the chat's model" here


def test_yaml_list_of_tools(tmp_path):
    a = agents.parse_agent(write(tmp_path, "y", "---\nname: y\ndescription: d\ntools:\n  - read_file\n"
                                 "  - web_search\n---\nbody"))
    assert a["tools"] == ["read_file", "web_search"]


@pytest.mark.parametrize("text", [
    "no frontmatter at all",
    "---\nname: x\n---\nmissing description",
    "---\ndescription: missing name\n---\nbody",
    "---\nname: Bad Name!\ndescription: d\n---\nbody",
    "---\nname: x\ndescription: d\nbody without a closing line",
])
def test_broken_files_are_none(tmp_path, text):
    assert agents.parse_agent(write(tmp_path, "broken", text)) is None


def test_model_ids():
    assert agents.MODEL_IDS == {"nano": "xyro-nano", "xyro": "xyro", "pro": "xyro-pro", "max": "xyro-max",
                                "ultra": "xyro-ultra", "inherit": None}
    assert agents.model_id({"model": "nano"}) == "xyro-nano"
    assert agents.model_id({"model": "inherit"}) is None


# --- listing --------------------------------------------------------------------
def test_list_reads_both_folders_and_xyro_wins(dirs):
    own, claude = dirs
    write(own, "explore", "---\nname: explore\ndescription: Xyro's explorer\n---\nmine")
    write(claude, "explore", "---\nname: explore\ndescription: Claude's explorer\n---\ntheirs")
    write(claude, "reviewer", "---\nname: reviewer\ndescription: Reviews code\n---\nreview")
    found = {a["name"]: a for a in agents.list_agents()}
    assert set(found) == {"explore", "reviewer"}
    assert found["explore"]["description"] == "Xyro's explorer"
    assert agents.get_agent("reviewer")["body"].strip() == "review"
    assert agents.get_agent("nobody") is None


def test_broken_file_is_skipped_with_a_log_line(dirs, caplog):
    own, claude = dirs
    write(own, "good", "---\nname: good\ndescription: d\n---\nbody")
    write(own, "bad", "---\nname: bad\nno closing line")
    (own / "binary.md").write_bytes(b"\xff\xfe\x00bad")
    with caplog.at_level(logging.WARNING, logger="xyro.agents"):
        names = [a["name"] for a in agents.list_agents()]
    assert names == ["good"]
    assert "bad.md" in caplog.text and "binary.md" in caplog.text


def test_missing_folders_are_fine(dirs):
    assert agents.list_agents() == []


def test_built_in_agents_ship_with_xyro():
    found = {a["name"]: a for a in agents.list_agents()}
    for name in ("explore", "general", "researcher", "designer"):
        assert name in found, name
        assert Path(found[name]["path"]).parent == agents.AGENTS_DIR
        assert found[name]["body"].strip()
    assert found["general"]["tools"] is None
    assert "write_file" not in found["explore"]["tools"] and "read_file" in found["explore"]["tools"]
    assert {"web_search", "web_fetch"} <= set(found["researcher"]["tools"])
    assert "write_file" not in found["researcher"]["tools"]
    assert "design_frame" in found["designer"]["tools"]
