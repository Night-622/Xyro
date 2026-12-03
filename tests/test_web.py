"""The page scripts must parse as ES modules (a syntax error blanks the whole site)."""
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent / "web"
NODE = shutil.which("node")


def module_syntax_error(src: Path, tmp_path: Path) -> str:
    """'' if `src` parses as an ES module, else node's error (node only checks .mjs files as modules)."""
    copy = tmp_path / (src.stem + ".mjs")
    shutil.copy(src, copy)
    r = subprocess.run([NODE, "--check", str(copy)], capture_output=True, text=True)
    return "" if r.returncode == 0 else (r.stderr or r.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("name", ["app.js", "slash.js", "nav.js", "design.js"])
def test_page_scripts_parse(name, tmp_path):
    assert module_syntax_error(WEB / name, tmp_path) == ""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_check_catches_a_broken_string(tmp_path):
    bad = tmp_path / "bad.js"
    bad.write_text('const x = "line one\nline two";\n', encoding="utf-8")
    assert "SyntaxError" in module_syntax_error(bad, tmp_path / "")
