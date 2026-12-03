"""The stable instructions must not change between chats or days, so they can be cached."""
from datetime import datetime
from pathlib import Path

from xyro.config import Config, ModelSpec
from xyro.prompt import build_messages, chat_context, stable_prompt


def cfg_with_memory(tmp_path: Path, memory: str = "likes Luau") -> Config:
    ws = tmp_path / "Xyro Files"
    (ws / ".xyro").mkdir(parents=True)
    (ws / ".xyro" / "memory.md").write_text(memory, encoding="utf-8")
    cfg = Config(workspace=ws)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "m.gguf",
                                kind="moe", role="testing", ctx=8192)
    return cfg


def test_stable_prompt_has_no_date_or_memory(tmp_path):
    p = stable_prompt(cfg_with_memory(tmp_path), "m", plan_mode=False)
    assert "likes Luau" not in p
    assert str(datetime.now().year) not in p


def test_stable_prompt_is_identical_across_calls(tmp_path):
    cfg = cfg_with_memory(tmp_path)
    assert stable_prompt(cfg, "m", False) == stable_prompt(cfg, "m", False)


def test_chat_context_has_date_and_memory(tmp_path):
    c = chat_context(cfg_with_memory(tmp_path))
    assert "likes Luau" in c and str(datetime.now().year) in c


def test_context_rides_on_first_user_message_only(tmp_path):
    cfg = cfg_with_memory(tmp_path)
    session = {"context": "CTX", "messages": [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "yo"},
        {"role": "user", "content": "again"}]}
    msgs = build_messages(cfg, "m", session)
    assert msgs[0]["role"] == "system"
    assert msgs[1]["content"].startswith("CTX") and msgs[1]["content"].endswith("hi")
    assert msgs[3]["content"] == "again"
    assert session["messages"][0]["content"] == "hi"  # history is not changed


def test_context_with_image_content(tmp_path):
    cfg = cfg_with_memory(tmp_path)
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}}
    session = {"context": "CTX", "messages": [
        {"role": "user", "content": [{"type": "text", "text": "look"}, img]}]}
    parts = build_messages(cfg, "m", session)[1]["content"]
    assert parts[0]["text"].startswith("CTX") and parts[0]["text"].endswith("look")
    assert parts[1] == img
    assert session["messages"][0]["content"][0]["text"] == "look"


def test_old_session_without_context_still_builds(tmp_path):
    cfg = cfg_with_memory(tmp_path)
    session = {"messages": [{"role": "user", "content": "hi"}]}
    assert build_messages(cfg, "m", session)[1]["content"] == "hi"
