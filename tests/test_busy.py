"""A chat must not silently kill another chat that is running on a different model."""
from xyro.server import busy_conflict


def test_no_conflict_when_idle():
    assert busy_conflict({}, "a", "xyro-mini") is None


def test_no_conflict_same_model():
    assert busy_conflict({"b": "xyro-mini"}, "a", "xyro-mini") is None


def test_no_conflict_with_itself():
    assert busy_conflict({"a": "xyro-ultra"}, "a", "xyro-mini") is None


def test_conflict_other_model_running():
    assert busy_conflict({"b": "xyro-ultra"}, "a", "xyro-mini") == "b"
