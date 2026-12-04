"""The GitHub bridge: which comments start Xyro, and what it posts back."""
from integrations.github import xyro_agent as A

COMMANDS = {"/nano": "xyro-nano", "/nyx": "xyro-nano", "/xyro": "xyro", "/elara": "xyro", "/pro": "xyro-pro",
            "/ultra": "xyro-ultra", "/lumen": "xyro-ultra"}


def test_a_comment_needs_the_mention_and_the_code():
    assert A.parse_request("@xyro 1234 fix the jump bug", "1234", COMMANDS) == {"task": "fix the jump bug", "model": None}
    assert A.parse_request("Hey @Xyro, code 1234: add a README line", "1234", COMMANDS)["task"] == "Hey , code : add a README line"
    assert A.parse_request("fix the jump bug 1234", "1234", COMMANDS) is None          # no mention
    assert A.parse_request("@xyro fix the jump bug", "1234", COMMANDS) is None         # no code
    assert A.parse_request("@xyro 12345 fix it", "1234", COMMANDS) is None             # the code must be a whole word
    assert A.parse_request("@xyro 1234", "1234", COMMANDS) is None                     # nothing to do
    assert A.parse_request("@xyro 1234 fix it", "", COMMANDS) is None                  # no code set up: never runs


def test_a_model_can_be_chosen_by_its_command():
    assert A.parse_request("@xyro 1234 /pro refactor the shop", "1234", COMMANDS) == {"task": "refactor the shop", "model": "xyro-pro"}
    assert A.parse_request("@xyro 1234 /Lumen think hard", "1234", COMMANDS)["model"] == "xyro-ultra"
    assert A.parse_request("@xyro 1234 /plan it", "1234", COMMANDS) == {"task": "/plan it", "model": None}


def test_only_the_owner_starts_it():
    assert A.allowed("OWNER")
    for other in ("COLLABORATOR", "MEMBER", "CONTRIBUTOR", "NONE", "FIRST_TIME_CONTRIBUTOR", ""):
        assert not A.allowed(other)


def test_chat_ids_and_branch_names_are_safe():
    assert A.session_id("Night-622/Xyro", 12) == "gh-Night-622-Xyro-12"
    assert A.branch_name(12, "20261204-1015") == "xyro/issue-12-20261204-1015"


def test_the_reply_comment():
    done = A.reply_comment("Elara", "Fixed it.\n\nDone.", pr_url="https://github.com/o/r/pull/3", error=None)
    assert "Elara" in done and "Fixed it." in done and "https://github.com/o/r/pull/3" in done
    nothing = A.reply_comment("Elara", "Nothing to change.", pr_url=None, error=None)
    assert "didn't change any files" in nothing
    failed = A.reply_comment("Elara", "", pr_url=None, error="Xyro isn't running")
    assert "Xyro isn't running" in failed
    long = A.reply_comment("Elara", "x" * 100000, pr_url=None, error=None)
    assert len(long) < 65000                                                           # GitHub's comment limit
