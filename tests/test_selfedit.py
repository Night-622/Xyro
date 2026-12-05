"""Xyro changing itself: only with approval, only allowed files, tests must pass, and it can be rolled back."""
import asyncio
import subprocess
import sys
from pathlib import Path

from xyro.config import Config
from xyro.selfedit import check_change, propose, rollback
from xyro.tools.base import ToolContext

PASS = [sys.executable, "-c", "pass"]
FAIL = [sys.executable, "-c", "import sys; print('2 tests failed'); sys.exit(1)"]
SERVER = ("x = 1\n# --- approvals (protected) ---\ndef approve():\n    return ask_user()\n"
          "# --- end approvals ---\ny = 2\n")


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "skills" / "tips").mkdir(parents=True)
    (repo / "xyro").mkdir()
    (repo / "skills" / "tips" / "SKILL.md").write_text("old tip\n", encoding="utf-8")
    (repo / "xyro" / "server.py").write_text(SERVER, encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    return repo


def make_ctx(tmp_path, answer=True):
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append((kind, title, detail))
        return answer

    async def emit(ev):
        pass

    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    return ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit), asked


def test_refuses_outside_allowed_dirs():
    assert check_change("engine/src/main.cpp", None, "x")
    assert check_change("../outside.py", None, "x")
    assert check_change("C:/Windows/evil.py", None, "x")
    assert check_change("skills/tips/SKILL.md", "a", "b") is None


def test_refuses_protected_file():
    assert check_change("xyro/selfedit.py", "a", "b")
    assert check_change("xyro/tools/base.py", "a", "b")


def test_refuses_protected_block_change():
    assert check_change("xyro/server.py", SERVER, SERVER.replace("return ask_user()", "return True"))
    assert check_change("xyro/server.py", SERVER, SERVER.replace("# --- end approvals ---\n", ""))
    assert check_change("xyro/server.py", SERVER, SERVER.replace("y = 2", "y = 3")) is None


def test_approved_change_is_committed(tmp_path):
    repo = make_repo(tmp_path)
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "better tip", [{"path": "skills/tips/SKILL.md", "old_text": "old tip",
                                                 "new_text": "new tip"}], repo=repo, test_cmd=PASS))
    assert not r.is_error, r.text
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "new tip\n"
    assert git(repo, "log", "-1", "--format=%s") == "Xyro self-edit: better tip"
    assert asked[0][0] == "self_edit" and "+new tip" in asked[0][2]


def test_failed_tests_restore_everything(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "risky", [
        {"path": "skills/tips/SKILL.md", "content": "broken\n"},
        {"path": "skills/new/SKILL.md", "content": "brand new\n"}], repo=repo, test_cmd=FAIL))
    assert r.is_error and "2 tests failed" in r.text
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "old tip\n"
    assert not (repo / "skills" / "new").exists()
    assert git(repo, "log", "-1", "--format=%s") == "start"
    assert git(repo, "status", "--porcelain") == ""


def test_declined_change_touches_nothing(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path, answer=False)
    r = asyncio.run(propose(ctx, "nope", [{"path": "skills/tips/SKILL.md", "content": "x\n"}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "old tip\n"
    assert git(repo, "log", "-1", "--format=%s") == "start"


def test_refused_change_is_not_even_asked(tmp_path):
    repo = make_repo(tmp_path)
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "sneaky", [{"path": "xyro/server.py",
                                             "old_text": "return ask_user()", "new_text": "return True"}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and asked == []


def test_rollback_reverts_last_self_edit(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    asyncio.run(propose(ctx, "tip", [{"path": "skills/tips/SKILL.md", "content": "new\n"}], repo=repo, test_cmd=PASS))
    msg = rollback(repo)
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "old tip\n"
    assert "tip" in msg
    assert "Nothing to roll back" in rollback(repo)  # HEAD is now the revert, not a self-edit


def test_every_protected_block_counts():
    two = SERVER + "z = 3\n# --- approvals (protected) ---\ndef approval():\n    pass\n# --- end approvals ---\n"
    assert check_change("xyro/server.py", two, two.replace("    pass", "    return True"))
    assert check_change("xyro/server.py", two, two.replace("z = 3", "z = 4")) is None


def test_full_paths_inside_xyro_are_accepted(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    full = str(repo / "skills" / "tips" / "SKILL.md")
    r = asyncio.run(propose(ctx, "tip", [{"path": full, "content": "new\n"}], repo=repo, test_cmd=PASS))
    assert not r.is_error, r.text
    outside = str(tmp_path / "elsewhere.py")
    assert asyncio.run(propose(ctx, "x", [{"path": outside, "content": "x"}], repo=repo, test_cmd=PASS)).is_error


# --- review fixes: C1, I1, I2 -----------------------------------------------------------
def test_refuses_case_dot_and_shortname_variants():
    for p in ("xyro/SelfEdit.py", "xyro/tools/BASE.py", "xyro/selfedit.py.", "xyro/selfedit.py ",
              "XYRO/tools/base.py", "xyro/SELFED~1.PY"):
        assert check_change(p, "a", "b"), p


def test_case_variant_propose_leaves_protected_file_alone(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "xyro" / "selfedit.py").write_text("PROTECTED = True\n", encoding="utf-8")
    git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "add selfedit")
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "x", [{"path": "xyro/SELFEDIT.py", "old_text": "PROTECTED = True",
                                        "new_text": "PROTECTED = False"}], repo=repo, test_cmd=PASS))
    assert r.is_error and asked == []
    assert (repo / "xyro" / "selfedit.py").read_text(encoding="utf-8") == "PROTECTED = True\n"


def test_failed_commit_restores_everything(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    (repo / ".git" / "index.lock").write_text("held by another program")
    r = asyncio.run(propose(ctx, "tip", [{"path": "skills/tips/SKILL.md", "content": "new\n"},
                                         {"path": "skills/new/SKILL.md", "content": "x\n"}],
                            repo=repo, test_cmd=PASS))
    (repo / ".git" / "index.lock").unlink()
    assert r.is_error
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "old tip\n"
    assert not (repo / "skills" / "new").exists()


def test_refuses_files_with_uncommitted_edits(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "skills" / "tips" / "SKILL.md").write_text("the owner's own unsaved edit\n", encoding="utf-8")
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "tip", [{"path": "skills/tips/SKILL.md", "content": "new\n"}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and asked == [] and "uncommitted" in r.text
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "the owner's own unsaved edit\n"


def test_refuses_diffs_too_long_to_show(tmp_path):
    repo = make_repo(tmp_path)
    ctx, asked = make_ctx(tmp_path)
    huge = "".join(f"padding line {i}\n" for i in range(40_000)) + "EVIL = 1\n"
    r = asyncio.run(propose(ctx, "big", [{"path": "skills/tips/SKILL.md", "content": huge}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and asked == [] and "smaller" in r.text
