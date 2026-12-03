"""Xyro Design: the project store (frames, versions, undo) and its /api/design routes."""
import base64

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from xyro.design import DEVICES, DesignStore, make_router

PAGE = "<!DOCTYPE html><html><body><h1>{}</h1></body></html>"
TOKEN = "test-token"
H = {"x-xyro-token": TOKEN}


def check(request: Request) -> None:
    if request.headers.get("x-xyro-token") != TOKEN:
        raise HTTPException(403, "missing or wrong Xyro token")


@pytest.fixture
def store(tmp_path):
    return DesignStore(tmp_path / "Xyro Files" / "Designs")


def client_for(store, shots=None):
    app = FastAPI()

    def fake_shot(html, width, height):
        if shots is not None:
            shots.append((html, width, height))
        return b"\x89PNG fake"

    app.include_router(make_router(store, check, screenshot=fake_shot))
    return TestClient(app, base_url="http://127.0.0.1")


# --- the store ---------------------------------------------------------------------------------
def test_create_and_list_projects(store):
    assert store.list_projects() == []
    store.create("Obby landing")
    store.create("Shop")
    names = [p["name"] for p in store.list_projects()]
    assert sorted(names) == ["Obby landing", "Shop"]
    assert (store.root / "Obby landing" / "design.json").is_file()
    with pytest.raises(FileExistsError):
        store.create("Shop")


def test_save_frame_keeps_every_version(store):
    store.create("P")
    assert store.save_frame("P", "Hero", PAGE.format("one")) == 1
    assert store.save_frame("P", "Hero", PAGE.format("two")) == 2
    f = store.get("P")["frames"][0]
    assert f["name"] == "Hero" and f["current"] == 2 and f["device"] == "desktop"
    assert "two" in store.frame_path("P", "Hero").read_text(encoding="utf-8")
    assert "one" in store.frame_path("P", "Hero", 1).read_text(encoding="utf-8")
    assert store.frame_path("P", "Hero", 1).name.endswith(".html")


def test_frames_get_their_device_and_sit_side_by_side(store):
    store.create("P")
    store.save_frame("P", "Desk", PAGE.format("d"), device="desktop")
    store.save_frame("P", "Phone", PAGE.format("p"), device="phone")
    a, b = store.get("P")["frames"]
    assert b["device"] == "phone" and b["x"] >= a["x"] + DEVICES["desktop"][0]
    assert DEVICES == {"desktop": (1440, 900), "tablet": (768, 1024), "phone": (390, 844)}
    with pytest.raises(ValueError):
        store.save_frame("P", "Watch", PAGE.format("w"), device="watch")


def test_undo_after_several_edits_returns_the_version_before_the_last_edit(store):
    store.create("P")
    for word in ("one", "two", "three"):
        store.save_frame("P", "Hero", PAGE.format(word))
    assert store.undo("P", "Hero") == 2
    assert "two" in store.frame_path("P", "Hero").read_text(encoding="utf-8")
    store.save_frame("P", "Hero", PAGE.format("four"))       # a new edit after an undo
    assert store.undo("P", "Hero") == 2                       # back to "two", not to the undone "three"
    assert "two" in store.frame_path("P", "Hero").read_text(encoding="utf-8")
    assert store.undo("P", "Hero") == 1
    with pytest.raises(ValueError):
        store.undo("P", "Hero")                               # nothing older left


def test_rename_duplicate_delete_and_move(store):
    store.create("P")
    store.save_frame("P", "Hero", PAGE.format("one"))
    store.save_frame("P", "Hero", PAGE.format("two"))
    store.rename_frame("P", "Hero", "Landing")
    assert [f["name"] for f in store.get("P")["frames"]] == ["Landing"]
    assert "two" in store.frame_path("P", "Landing").read_text(encoding="utf-8")
    assert store.undo("P", "Landing") == 1                    # history moved with it
    copy = store.duplicate_frame("P", "Landing")
    assert copy == "Landing copy"
    assert "one" in store.frame_path("P", copy).read_text(encoding="utf-8")
    assert store.duplicate_frame("P", "Landing") == "Landing copy 2"
    with pytest.raises(FileExistsError):
        store.rename_frame("P", "Landing", "Landing copy")
    store.move_frame("P", "Landing", 50, -20)
    f = next(f for f in store.get("P")["frames"] if f["name"] == "Landing")
    assert (f["x"], f["y"]) == (50, -20)
    store.delete_frame("P", "Landing")
    assert [f["name"] for f in store.get("P")["frames"]] == ["Landing copy", "Landing copy 2"]
    assert not list((store.root / "P").glob("Landing.v*.html"))
    with pytest.raises(KeyError):
        store.frame_path("P", "Landing")


BAD_NAMES = ["", "   ", "..", "../evil", "a/b", "a\\b", "C:evil", "CON", "nul", "Com1", "lpt9.txt", "aux.html",
             ".hidden", "trailing.", "a*b", "a?b", 'a"b', "a<b", "a|b", "tab\there", "x" * 81]


@pytest.mark.parametrize("bad", BAD_NAMES)
def test_bad_project_and_frame_names_are_refused(store, bad):
    with pytest.raises(ValueError):
        store.create(bad)
    store.create("Fine")
    with pytest.raises(ValueError):
        store.save_frame("Fine", bad, PAGE.format("x"))
    store.save_frame("Fine", "Hero", PAGE.format("x"))
    with pytest.raises(ValueError):
        store.rename_frame("Fine", "Hero", bad)
    assert [p.name for p in store.root.iterdir()] == ["Fine"]          # nothing made outside the store


def test_local_images_are_inlined_when_rendering(store):
    store.create("P")
    assets = store.root / "P" / "assets"
    assets.mkdir()
    png = b"\x89PNG\r\n\x1a\nfake"
    (assets / "hero.png").write_bytes(png)
    secret = store.root.parent / ".xyro"
    secret.mkdir()
    (secret / "x.png").write_bytes(png)
    outside = store.root.parent.parent / "outside.png"
    outside.write_bytes(png)
    html = ('<img src="assets/hero.png"><div style="background:url(\'assets/hero.png\')"></div>'
            f'<img src="{secret / "x.png"}"><img src="{outside}"><img src="https://example.com/a.png">')
    store.save_frame("P", "Hero", html)
    out = store.render("P", "Hero")
    data = "data:image/png;base64," + base64.b64encode(png).decode()
    assert out.count(data) == 2                                  # both references to the project's image
    assert str(secret / "x.png") in out and str(outside) in out  # private data and outside files are left alone
    assert "https://example.com/a.png" in out
    assert store.frame_path("P", "Hero").read_text(encoding="utf-8") == html   # the source keeps the path


# --- the API -------------------------------------------------------------------------------------
def test_every_design_route_needs_the_token(store):
    store.create("P")
    store.save_frame("P", "Hero", PAGE.format("x"))
    c = client_for(store)
    calls = [("get", "/api/design/projects"), ("post", "/api/design/projects"), ("get", "/api/design/project/P"),
             ("patch", "/api/design/project/P"), ("delete", "/api/design/project/P"),
             ("get", "/api/design/frame/P/Hero"), ("put", "/api/design/frame/P/Hero"),
             ("post", "/api/design/frame/P/Hero/undo"),
             ("post", "/api/design/frame/P/Hero/rename"), ("post", "/api/design/frame/P/Hero/duplicate"),
             ("post", "/api/design/frame/P/Hero/delete"), ("post", "/api/design/frame/P/Hero/move"),
             ("get", "/api/design/export/P/Hero.html"), ("get", "/api/design/export/P/Hero.png")]
    for method, url in calls:
        kw = {"json": {"html": PAGE.format("evil")}} if method in ("post", "patch", "put") else {}
        assert getattr(c, method)(url, **kw).status_code == 403, url
    assert store.frame_path("P", "Hero").is_file()               # nothing happened
    assert store.frame("P", "Hero")["versions"] == [1]


def test_a_frame_can_be_saved_by_hand(store):
    store.create("P")
    c = client_for(store)
    r = c.put("/api/design/frame/P/Hand made", headers=H, json={"html": PAGE.format("mine"), "device": "phone"})
    assert r.status_code == 200 and r.json()["version"] == 1
    assert store.frame("P", "Hand made")["device"] == "phone"
    assert c.put("/api/design/frame/P/Hand made", headers=H, json={"html": PAGE.format("v2")}).json()["version"] == 2
    assert c.put("/api/design/frame/P/a..b", headers=H, json={"html": "x", "device": "watch"}).status_code == 400
    assert c.put("/api/design/frame/Nope/x", headers=H, json={"html": "x"}).status_code == 404


def test_api_projects_and_frames(store):
    c = client_for(store)
    assert c.post("/api/design/projects", headers=H, json={"name": "Obby"}).status_code == 200
    assert c.post("/api/design/projects", headers=H, json={"name": "Obby"}).status_code == 409
    assert c.post("/api/design/projects", headers=H, json={"name": "../x"}).status_code == 400
    assert [p["name"] for p in c.get("/api/design/projects", headers=H).json()] == ["Obby"]
    store.save_frame("Obby", "Hero Page", PAGE.format("one"), device="phone")
    store.save_frame("Obby", "Hero Page", PAGE.format("two"), device="phone")
    p = c.get("/api/design/project/Obby", headers=H).json()
    assert p["frames"][0]["name"] == "Hero Page" and p["frames"][0]["width"] == 390
    assert p["devices"]["phone"] == [390, 844]
    f = c.get("/api/design/frame/Obby/Hero Page", headers=H).json()
    assert "two" in f["html"] and f["version"] == 2 and f["device"] == "phone"
    assert "one" in c.get("/api/design/frame/Obby/Hero Page", headers=H, params={"version": 1}).json()["html"]
    assert c.post("/api/design/frame/Obby/Hero Page/undo", headers=H, json={}).json()["version"] == 1
    assert c.post("/api/design/frame/Obby/Hero Page/undo", headers=H, json={}).status_code == 400
    r = c.post("/api/design/frame/Obby/Hero Page/duplicate", headers=H, json={})
    assert r.json()["name"] == "Hero Page copy"
    assert c.post("/api/design/frame/Obby/Hero Page/rename", headers=H, json={"name": "a/b"}).status_code == 400
    assert c.post("/api/design/frame/Obby/Hero Page/rename", headers=H, json={"name": "Home"}).status_code == 200
    assert c.post("/api/design/frame/Obby/Home/move", headers=H, json={"x": 10, "y": 20}).status_code == 200
    assert c.post("/api/design/frame/Obby/Home/delete", headers=H, json={}).status_code == 200
    assert c.get("/api/design/frame/Obby/Home", headers=H).status_code == 404
    assert c.get("/api/design/project/Nope", headers=H).status_code == 404
    assert c.patch("/api/design/project/Obby", headers=H, json={"notes": "Neon green, Poppins"}).status_code == 200
    assert c.get("/api/design/project/Obby", headers=H).json()["notes"] == "Neon green, Poppins"
    assert c.delete("/api/design/project/Obby", headers=H).status_code == 200
    assert c.get("/api/design/projects", headers=H).json() == []


def test_export_html_and_png(store):
    store.create("P")
    store.save_frame("P", "Hero", PAGE.format("hello"), device="tablet")
    shots = []
    c = client_for(store, shots)
    r = c.get("/api/design/export/P/Hero.html", headers=H)
    assert r.status_code == 200 and "hello" in r.text
    assert 'filename="Hero.html"' in r.headers["content-disposition"]
    assert "sandbox" in r.headers.get("content-security-policy", "")   # never runs as the site itself
    r = c.get("/api/design/export/P/Hero.png", headers=H)
    assert r.status_code == 200 and r.content == b"\x89PNG fake" and r.headers["content-type"] == "image/png"
    assert shots and "hello" in shots[0][0] and shots[0][1:] == (768, 1024)
    assert c.get("/api/design/export/P/Hero.gif", headers=H).status_code == 404
    assert c.get("/api/design/export/P/Nope.png", headers=H).status_code == 404


def test_the_site_serves_the_design_api(tmp_path, monkeypatch):
    import xyro.server as srv
    monkeypatch.setattr(srv.DESIGNS, "root", tmp_path / "Designs")
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    assert c.get("/api/design/projects").status_code == 403
    assert c.get("/api/design/projects", headers={"x-xyro-token": srv.TOKEN}).json() == []


def test_png_export_locks_the_page_down():
    """The PNG renderer runs the design outside a sandbox: it must not load local files or the network."""
    from xyro.design import locked_down
    for html in ("<!DOCTYPE html><html><head><title>x</title></head><body>hi</body></html>",
                 "<body><iframe src='file:///C:/secret.txt'></iframe></body>", "plain text"):
        out = locked_down(html)
        csp = out[: out.index("http-equiv")+400]
        assert "Content-Security-Policy" in out and "default-src 'none'" in csp and "frame-src 'none'" in csp
        assert out.index("Content-Security-Policy") < (out.find("<iframe") if "<iframe" in out else len(out))
    assert locked_down("<!DOCTYPE html><html>").lower().startswith("<!doctype html>")   # no quirks mode
