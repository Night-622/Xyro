"""How the model server is started for each placement. Run:  .venv\\Scripts\\python -m pytest -q"""
from pathlib import Path

from xyro.config import Config, ModelSpec
from xyro.models import ModelManager


def spec(tmp_path: Path, kind: str, placement: str = "experts-in-ram") -> ModelSpec:
    f = tmp_path / "m.gguf"
    f.write_bytes(b"GGUF")
    return ModelSpec(id="m", display="M", command="/m", file=f, kind=kind, role="",
                     ctx=8192, placement=placement)


def args(tmp_path: Path, s: ModelSpec) -> list[str]:
    return ModelManager(Config(workspace=tmp_path / "ws")).args_for(s)


def test_moe_models_keep_experts_in_ram_by_default(tmp_path):
    a = args(tmp_path, spec(tmp_path, "moe-streamed"))
    assert a[a.index("-ot") + 1] == "exps=CPU" and a[a.index("-ngl") + 1] == "all"


def test_fit_placement_leaves_layers_and_experts_to_llama_fit(tmp_path):
    # Ultra's dense weights alone are 21 GiB: forcing them all onto the 8 GB GPU
    # left no room for the compute buffer, so --fit must be free to choose.
    a = args(tmp_path, spec(tmp_path, "moe-streamed", placement="fit"))
    assert "-ngl" not in a and "-ot" not in a
    assert "--fit-target" in a and a[a.index("-ub") + 1] == "2048"


def test_load_failure_is_reported_not_stuck(tmp_path):
    import asyncio
    import time

    import pytest

    from xyro.models import ModelError

    bad = tmp_path / "bad.gguf"
    bad.write_bytes(b"not a gguf")
    s = ModelSpec(id="bad", display="Bad", command="/bad", file=bad, kind="moe", role="", ctx=2048)
    cfg = Config(workspace=tmp_path / "ws", backend_port=8899)
    cfg.models["bad"] = s
    cfg.workspace.mkdir()
    mgr = ModelManager(cfg, load_timeout=60)
    t = time.monotonic()
    with pytest.raises(ModelError):
        asyncio.run(mgr.ensure("bad"))
    assert time.monotonic() - t < 60
    assert mgr.progress["state"] == "error"
