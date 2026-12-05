"""Fewer dead ends: big self-edits through a draft file, forgiving propose_change input, long commands,
commands that would change Xyro itself, and a nudge after repeated tool failures."""
import asyncio
from pathlib import Path

from tests.test_selfedit import PASS, make_ctx, make_repo
from xyro.agent import streak_note
from xyro.config import ROOT
from xyro.selfedit import propose
from xyro.tools import files
from xyro.tools.system import LONG_COMMAND, changes_xyro, powershell_args


def test_big_rewrite_goes_in_from_a_draft_file(tmp_path):
    repo = make_repo(tmp_path)
    ctx, asked = make_ctx(tmp_path)
    draft = ctx.workspace / "drafts" / "SKILL.md"
    draft.parent.mkdir(parents=True)
    draft.write_text("brand new tip\n" * 3000, encoding="utf-8")
    r = asyncio.run(propose(ctx, "rewrite", [{"path": "skills/tips/SKILL.md", "from_file": "drafts/SKILL.md"}],
                            repo=repo, test_cmd=PASS))
    assert not r.is_error, r.text
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8").startswith("brand new tip")
    assert asked and asked[0][0] == "self_edit"


def test_missing_draft_says_how_to_make_one(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "x", [{"path": "skills/tips/SKILL.md", "from_file": "drafts/nope.md"}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and "write_file" in r.text


def test_new_text_alone_is_the_whole_file_when_it_clearly_is(tmp_path):
    repo = make_repo(tmp_path)
    ctx, _ = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "whole", [{"path": "skills/tips/SKILL.md", "new_text": "a better tip\n"}],
                            repo=repo, test_cmd=PASS))
    assert not r.is_error, r.text
    assert (repo / "skills" / "tips" / "SKILL.md").read_text(encoding="utf-8") == "a better tip\n"


def test_a_short_new_text_alone_is_refused_with_a_clear_reason(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "skills" / "tips" / "SKILL.md").write_text("line\n" * 200, encoding="utf-8")
    import subprocess
    subprocess.run(["git", "commit", "-qam", "longer"], cwd=repo, capture_output=True)
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(propose(ctx, "x", [{"path": "skills/tips/SKILL.md", "new_text": "tiny\n"}],
                            repo=repo, test_cmd=PASS))
    assert r.is_error and "old_text" in r.text and asked == []


def test_write_file_can_build_a_long_file_in_pieces(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    asyncio.run(files.write_file(ctx, "drafts/app.js", "part one\n"))
    r = asyncio.run(files.write_file(ctx, "drafts/app.js", "part two\n", append=True))
    assert not r.is_error
    assert (ctx.workspace / "drafts" / "app.js").read_text(encoding="utf-8") == "part one\npart two\n"


def test_long_commands_run_from_a_script_file():
    args, script = powershell_args("Write-Output hi")
    assert script is None and args[-2:] == ["-Command", "Write-Output hi"]
    long = "Write-Output '" + "x" * (LONG_COMMAND + 10) + "'"
    args, script = powershell_args(long)
    try:
        assert script is not None and script.suffix == ".ps1" and args[-2:] == ["-File", str(script)]
        assert script.read_text(encoding="utf-8-sig") == long
    finally:
        script.unlink(missing_ok=True)


def test_commands_that_would_change_xyro_are_spotted(tmp_path):
    root = str(ROOT)
    assert changes_xyro(f'Copy-Item C:\\temp\\app.js "{root}\\web\\app.js"', tmp_path)
    assert changes_xyro('Set-Content web/app.js "x"', ROOT)
    assert not changes_xyro(f'cd "{root}" ; git status', tmp_path)
    assert not changes_xyro(f'cd "{root}" ; git add -A ; git commit -m "x" ; git push origin xyro-engine', tmp_path)
    assert not changes_xyro("python -m pytest -q", ROOT)
    assert not changes_xyro("git log --oneline | Select-Object -First 5", ROOT)
    assert not changes_xyro("Remove-Item C:\\temp\\x.txt", tmp_path)        # nothing to do with Xyro


def test_a_command_changing_xyro_asks_as_a_self_edit(tmp_path):
    from xyro.tools import system
    ctx, asked = make_ctx(tmp_path, answer=False)
    r = asyncio.run(system.run_command(ctx, f'Set-Content "{ROOT}\\web\\x.txt" hi'))
    assert r.is_error and asked[0][0] == "self_edit" and "propose_change" in r.text
    assert not (Path(ROOT) / "web" / "x.txt").exists()


def test_repeated_failures_get_a_stop_and_choose_nudge():
    assert streak_note(1) == "" and streak_note(2) == ""
    assert "Choosing a method" in streak_note(3)
    assert streak_note(4) == ""
    assert "tell the owner" in streak_note(5)
