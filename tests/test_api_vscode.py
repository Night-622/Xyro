"""API additions for the VS Code extension: model names and greetings, and undo for API chats."""
from xyro import personality as P

from test_api import auth, events, make_app


def test_models_carry_display_command_and_greeting(tmp_path, monkeypatch):
    folder = tmp_path / "personas"
    folder.mkdir()
    (folder / "xyro.md").write_text("---\nname: Vesper\ncommand: vesper\nfirst_words: Ah, finally.\n---\n\n"
                                    "You are calm.\n", encoding="utf-8")
    monkeypatch.setattr(P, "PERSONA_DIR", folder)
    client, keys, runner, *_ = make_app(tmp_path)
    runner.cfg.models["xyro"].display = "Vesper"          # what personality.apply() does on the live site
    runner.cfg.models["xyro"].command = "/vesper"
    _, plain = keys.create("app")
    data = {m["id"]: m for m in client.get("/v1/models", headers=auth(plain)).json()["data"]}
    assert data["xyro"]["display"] == "Vesper" and data["xyro"]["command"] == "/vesper"
    assert data["xyro"]["greeting"] == "Ah, finally."
    assert data["xyro-mini"]["display"] == "xyro-mini" and data["xyro-mini"]["greeting"] == ""
    assert data["xyro"]["name"] == "Vesper"                 # the old field stays


def _chat_with_a_change(client, plain, runner, tmp_path):
    """One finished API chat whose turn 1 overwrote a file."""
    target = tmp_path / "proj" / "a.lua"
    target.parent.mkdir()
    target.write_text("old", encoding="utf-8")
    with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                       json={"message": "hi", "model": "xyro", "session_id": "u1"}) as r:
        sid = events(r)[0]["id"]
    runner.checkpoints.save(sid, 1, target)
    target.write_text("new", encoding="utf-8")
    s = runner.sessions[sid]
    s["ui"][-1]["checkpoint"] = {"turn": 1, "files": [str(target.resolve())]}
    return sid, target


def test_undo_restores_an_api_chats_files(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    r = client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain))
    assert r.status_code == 200 and r.json()["restored"] == [str(target.resolve())]
    assert target.read_text(encoding="utf-8") == "old"
    s = runner.sessions[sid]
    assert s["ui"][-1]["checkpoint"]["undone"] is True
    assert "undid your file changes from turn 1" in s["messages"][-1]["content"]


def test_undo_needs_the_key_that_owns_the_chat(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, a = keys.create("a")
    _, b = keys.create("b")
    sid, target = _chat_with_a_change(client, a, runner, tmp_path)
    assert client.post(f"/v1/xyro/undo/{sid}/1").status_code == 401
    assert client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(b)).status_code == 404
    assert client.post("/v1/xyro/undo/api-nope/1", headers=auth(a)).status_code == 404
    assert client.post("/v1/xyro/undo/..%2Fx/1", headers=auth(a)).status_code == 404
    assert target.read_text(encoding="utf-8") == "new"
    assert "api-nope" not in runner.sessions                 # asking about a chat doesn't create one


def test_undo_finds_a_chat_saved_before_a_restart(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    runner.save(runner.sessions[sid])
    runner.sessions.clear()                                   # as after the site restarts
    r = client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain))
    assert r.status_code == 200 and target.read_text(encoding="utf-8") == "old"


def test_undo_waits_for_a_running_chat(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    runner.active[sid] = "xyro"
    r = client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain))
    assert r.status_code == 409 and target.read_text(encoding="utf-8") == "new"


def test_undo_with_nothing_recorded_restores_nothing(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    r = client.post(f"/v1/xyro/undo/{sid}/7", headers=auth(plain))
    assert r.status_code == 200 and r.json()["restored"] == []
    assert target.read_text(encoding="utf-8") == "new"


# --- diffs: the file as it was before a turn, from the turn's checkpoint --------------------------------
def test_session_event_gives_the_turn(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    for n in (1, 2):
        with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                           json={"message": "hi", "model": "xyro", "session_id": "t"}) as r:
            assert events(r)[0]["turn"] == n


def test_original_gives_the_file_before_the_turn(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    r = client.get(f"/v1/xyro/original/{sid}/1", headers=auth(plain), params={"path": str(target)})
    assert r.status_code == 200 and r.json() == {"path": str(target.resolve()), "existed": True, "text": "old"}


def test_original_of_a_new_file_says_it_did_not_exist(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, _ = _chat_with_a_change(client, plain, runner, tmp_path)
    new = tmp_path / "proj" / "new.lua"
    runner.checkpoints.save(sid, 1, new)
    new.write_text("made", encoding="utf-8")
    r = client.get(f"/v1/xyro/original/{sid}/1", headers=auth(plain), params={"path": str(new)})
    assert r.json() == {"path": str(new.resolve()), "existed": False, "text": ""}


def test_original_only_reads_files_the_turn_saved(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, a = keys.create("a")
    _, b = keys.create("b")
    sid, target = _chat_with_a_change(client, a, runner, tmp_path)
    other = tmp_path / "secret.txt"
    other.write_text("no", encoding="utf-8")
    assert client.get(f"/v1/xyro/original/{sid}/1", headers=auth(a), params={"path": str(other)}).status_code == 404
    assert client.get(f"/v1/xyro/original/{sid}/2", headers=auth(a), params={"path": str(target)}).status_code == 404
    assert client.get(f"/v1/xyro/original/{sid}/1", headers=auth(b), params={"path": str(target)}).status_code == 404
    assert client.get(f"/v1/xyro/original/{sid}/1", params={"path": str(target)}).status_code == 401


def test_original_of_a_binary_file_is_refused(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, _ = _chat_with_a_change(client, plain, runner, tmp_path)
    img = tmp_path / "proj" / "a.png"
    img.write_bytes(b"\x89PNG\x00\xff\xfe")
    runner.checkpoints.save(sid, 1, img)
    r = client.get(f"/v1/xyro/original/{sid}/1", headers=auth(plain), params={"path": str(img)})
    assert r.status_code == 415
