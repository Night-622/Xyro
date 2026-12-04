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


# --- review fixes -----------------------------------------------------------------------------------
def test_a_chat_id_in_other_letters_case_is_not_a_second_chat(tmp_path):
    """Windows file names ignore case: "U1" must not load a second copy of chat "u1" and slip past
    the running-chat check."""
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    runner.save(runner.sessions[sid])
    runner.active[sid] = "xyro"
    r = client.post(f"/v1/xyro/undo/{sid.upper()}/1", headers=auth(plain))
    assert r.status_code in (404, 409) and target.read_text(encoding="utf-8") == "new"
    assert sid.upper() not in runner.sessions


def test_original_refuses_network_paths(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    for p in (r"\attacker\share\x", "//attacker/share/x"):
        r = client.get(f"/v1/xyro/original/{sid}/1", params={"path": p}, headers=auth(plain))
        assert r.status_code in (400, 404)


def test_original_of_a_file_inside_a_new_folder_says_it_did_not_exist(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, _ = _chat_with_a_change(client, plain, runner, tmp_path)
    inner = tmp_path / "proj" / "newdir" / "deep" / "b.lua"
    runner.checkpoints.save(sid, 1, inner)                  # records only the topmost new folder
    r = client.get(f"/v1/xyro/original/{sid}/1", params={"path": str(inner)}, headers=auth(plain))
    assert r.status_code == 200 and r.json()["existed"] is False


def test_undo_twice_does_nothing_the_second_time(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, target = _chat_with_a_change(client, plain, runner, tmp_path)
    assert client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain)).json()["restored"]
    target.write_text("edited after the undo", encoding="utf-8")
    r = client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain))
    assert r.json()["restored"] == [] and target.read_text(encoding="utf-8") == "edited after the undo"


def test_undo_keeps_a_new_folder_the_owner_added_files_to_later(tmp_path):
    import os, time as _t
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    sid, _ = _chat_with_a_change(client, plain, runner, tmp_path)
    folder = tmp_path / "proj" / "made-by-xyro"
    runner.checkpoints.save(sid, 1, folder / "x.lua")       # the reply creates the folder...
    folder.mkdir()
    (folder / "x.lua").write_text("from xyro", encoding="utf-8")
    s = runner.sessions[sid]
    s["ui"][-1]["checkpoint"]["files"].append(str(folder.resolve()))
    s["ui"][-1]["checkpoint"]["ended"] = _t.time() - 600   # ...and the reply ended 10 minutes ago
    mine = folder / "mine.lua"                              # the owner added a file since
    mine.write_text("owner's work", encoding="utf-8")
    client.post(f"/v1/xyro/undo/{sid}/1", headers=auth(plain))
    assert mine.read_text(encoding="utf-8") == "owner's work"


def test_an_app_can_say_nobody_is_there_to_answer_questions(tmp_path, monkeypatch):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    seen = {}
    real = runner.start_chat

    def spy(*a, **k):
        seen.update(k)
        return real(*a, **k)
    monkeypatch.setattr(runner, "start_chat", spy)
    with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                       json={"message": "hi", "model": "xyro", "session_id": "q1", "questions": False}) as r:
        events(r)
    assert seen.get("questions") is False
    with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                       json={"message": "hi", "model": "xyro", "session_id": "q2"}) as r:
        events(r)
    assert seen.get("questions") is True
