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
    s = spec(tmp_path, "moe-streamed", placement="fit")
    s.ubatch = 2048
    a = args(tmp_path, s)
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


def test_cache_key_changes_with_instructions_or_tools():
    from xyro.models import cache_key
    tools = [{"type": "function", "function": {"name": "read_file"}}]
    k = cache_key("xyro-mini", "You are Xyro.", tools)
    assert k == cache_key("xyro-mini", "You are Xyro.", tools)
    assert k.startswith("xyro-mini-") and k.endswith(".bin")
    assert k != cache_key("xyro-mini", "You are Xyro!", tools)
    assert k != cache_key("xyro-mini", "You are Xyro.", tools + [{"type": "function", "function": {"name": "x"}}])
    assert k != cache_key("xyro-max", "You are Xyro.", tools)


def test_args_have_one_slot_and_save_path(tmp_path):
    a = args(tmp_path, spec(tmp_path, "moe"))
    assert a[a.index("-np") + 1] == "1"
    folder = tmp_path / "ws" / ".xyro" / "prompt-cache"
    assert a[a.index("--slot-save-path") + 1] == str(folder) and folder.is_dir()


def test_ubatch_and_threads_from_config(tmp_path):
    s = spec(tmp_path, "moe-streamed")
    s.ubatch, s.threads = 4096, 16
    a = args(tmp_path, s)
    assert a[a.index("-ub") + 1] == "4096" and a[a.index("-b") + 1] == "4096"
    assert a[a.index("-t") + 1] == "16"
    plain = args(tmp_path, spec(tmp_path, "moe"))
    assert "-ub" not in plain and plain[plain.index("-t") + 1] == "8"


def test_restore_only_on_the_first_request(tmp_path, monkeypatch):
    import asyncio
    import httpx

    async def no_calls(*a, **k):
        raise AssertionError("must not ask the server to restore into a warm slot")

    monkeypatch.setattr(httpx.AsyncClient, "post", no_calls)
    mgr = ModelManager(Config(workspace=tmp_path / "ws"))
    mgr._cache_folder()
    assert asyncio.run(mgr.restore_prompt("k.bin")) is False      # nothing saved yet
    (mgr.cache_dir / "k.bin").write_bytes(b"x")                    # saved after that first request
    assert asyncio.run(mgr.restore_prompt("k.bin")) is False      # the slot is already warm: don't reload


# --- Xyro Engine ------------------------------------------------------------------------------------
def test_xyro_engine_models_start_xyro_server_with_their_arguments(tmp_path, monkeypatch):
    import xyro.models as models_mod
    exe = tmp_path / "xyro-server.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(models_mod, "XYRO_SERVER", exe)
    s = spec(tmp_path, "moe-streamed", placement="fit")
    s.engine, s.engine_args = "xyro", ["-ngl", "0", "-ot", "blk=XYRO_PINNED"]
    a = args(tmp_path, s)
    assert a[0] == str(exe) and a[-4:] == ["-ngl", "0", "-ot", "blk=XYRO_PINNED"]


def test_missing_xyro_server_falls_back_to_llama_server(tmp_path, monkeypatch):
    import xyro.models as models_mod
    monkeypatch.setattr(models_mod, "XYRO_SERVER", tmp_path / "not-built.exe")
    s = spec(tmp_path, "moe-streamed", placement="fit")
    s.engine, s.engine_args = "xyro", ["-ngl", "0", "-ot", "blk=XYRO_PINNED"]
    a = args(tmp_path, s)
    assert a[0].endswith("llama-server.exe") and "XYRO_PINNED" not in " ".join(a)


def test_mtp_models_use_multi_token_prediction(tmp_path):
    s = spec(tmp_path, "moe")
    assert "--spec-type" not in args(tmp_path, s)
    s.mtp = True
    a = args(tmp_path, s)
    assert a[a.index("--spec-type") + 1] == "draft-mtp"


def test_a_separate_mtp_file_is_loaded_as_the_draft(tmp_path):
    s = spec(tmp_path, "dense")
    s.mtp = True
    s.mtp_file = tmp_path / "mtp-head.gguf"
    assert "-md" not in args(tmp_path, s)              # not downloaded: plain MTP flag only
    s.mtp_file.write_bytes(b"GGUF")
    a = args(tmp_path, s)
    assert a[a.index("-md") + 1] == str(s.mtp_file) and "draft-mtp" in a


def test_config_reads_the_mtp_file(tmp_path):
    from xyro import config
    toml = tmp_path / "x.toml"
    toml.write_text(f"""workspace = '{(tmp_path / "ws").as_posix()}'
[models.p]
display = "P"
command = "/p"
file = 'C:/m.gguf'
mtp = true
mtp_file = 'C:/XyroModels/xyro/MTP/mtp.gguf'
""", encoding="utf-8")
    cfg = config.load(toml)
    assert cfg.models["p"].mtp_file.as_posix().endswith("MTP/mtp.gguf")


def test_the_memory_notes_can_be_stored_at_8_bit(tmp_path):
    s = spec(tmp_path, "dense")
    assert "-ctk" not in args(tmp_path, s)
    s.kv_type = "q8_0"
    a = args(tmp_path, s)
    assert a[a.index("-ctk") + 1] == "q8_0" and a[a.index("-ctv") + 1] == "q8_0"


def test_config_reads_the_memory_note_type(tmp_path):
    from xyro import config
    toml = tmp_path / "x.toml"
    toml.write_text(f"""workspace = '{(tmp_path / "ws").as_posix()}'
[models.p]
display = "P"
command = "/p"
file = 'C:/m.gguf'
ctx = 65536
kv_type = "q8_0"
""", encoding="utf-8")
    m = config.load(toml).models["p"]
    assert m.kv_type == "q8_0" and m.ctx == 65536


# --- memory that grows when a chat needs it -------------------------------------------------------
def test_a_model_grows_to_its_bigger_memory_and_back(tmp_path):
    import asyncio
    s = spec(tmp_path, "dense")
    s.ctx, s.max_ctx = 65536, 131072
    m = ModelManager(Config(workspace=tmp_path / "ws"))
    assert m.ctx_size(s.id, s) == 65536 and m.can_grow(s)
    a = m.args_for(s)
    assert a[a.index("-c") + 1] == "65536"
    m.grown.add(s.id)
    assert m.ctx_size(s.id, s) == 131072 and not m.can_grow(s)
    a = m.args_for(s)
    assert a[a.index("-c") + 1] == "131072"
    s2 = spec(tmp_path, "dense")
    s2.max_ctx = 0
    assert not m.can_grow(s2)

    async def switch():                      # loading another model resets it to its normal size
        m.current = s.id
        await m._stop()
    asyncio.run(switch())
    assert s.id not in m.grown
