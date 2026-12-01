"""Scelta del modello di separazione con hardware simulato (nessuna GPU necessaria)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import Database
from app.errors import AppError
from app.hardware import (
    Device,
    GpuInfo,
    HardwareInfo,
    Profile,
    RuntimeInfo,
    build_profiles,
    recommend,
)
from app.separation import jobs as sep_jobs
from app.separation.install import auto_selection
from app.separation.models import (
    DOWNLOAD_CHECKS,
    MODELS,
    corrupted_files,
    is_installed,
    models_dir,
    sha256_of,
)
from app.separation.runner import _classify
from app.separation.selection import Facts, candidates_for, choose
from app.worker.context import JobError

BOTH = frozenset({"htdemucs_6s", "bs_roformer_sw"})
LIGHT_ONLY = frozenset({"htdemucs_6s"})


def facts(
    *,
    cuda: bool = False,
    gpu: str | None = None,
    vram_gb: int = 0,
    ram_gb: float | None = 32.0,
    installed: frozenset[str] = BOTH,
) -> Facts:
    return Facts(
        cuda_ready=cuda,
        gpu_name=gpu,
        vram_mb=vram_gb * 1024,
        ram_gb=ram_gb,
        cpu_cores=8,
        installed=installed,
    )


RTX = {"cuda": True, "gpu": "NVIDIA GeForce RTX 3080 Ti", "vram_gb": 12}


# ----------------------------------------------------------- scelta automatica


def test_cpu_only_keeps_htdemucs() -> None:
    choice = choose(facts())
    assert (choice.model.id, choice.device) == ("htdemucs_6s", Device.CPU)
    assert choice.automatic
    assert choice.skipped[0][0] == "bs_roformer_sw"
    assert "BS-RoFormer SW non è utilizzabile" in choice.reason


def test_rtx_3080_ti_uses_roformer_on_gpu() -> None:
    choice = choose(facts(**RTX))  # type: ignore[arg-type]
    assert (choice.model.id, choice.device) == ("bs_roformer_sw", Device.CUDA)
    assert "qualità più alta" in choice.reason and "RTX 3080 Ti" in choice.reason
    assert choice.skipped == []


def test_best_model_not_installed_falls_back_to_installed() -> None:
    choice = choose(facts(**RTX, installed=LIGHT_ONLY))  # type: ignore[arg-type]
    assert (choice.model.id, choice.device) == ("htdemucs_6s", Device.CUDA)
    assert choice.skipped == [("bs_roformer_sw", "Non installato")]


def test_small_gpu_skips_roformer_with_vram_reason() -> None:
    choice = choose(facts(cuda=True, gpu="GTX 1660", vram_gb=6))
    assert (choice.model.id, choice.device) == ("htdemucs_6s", Device.CUDA)
    assert "8 GB di VRAM" in choice.skipped[0][1] and "6 GB" in choice.skipped[0][1]


def test_gpu_without_torch_cuda_uses_cpu() -> None:
    choice = choose(facts(cuda=False, gpu="RTX 3080 Ti", vram_gb=12))
    assert (choice.model.id, choice.device) == ("htdemucs_6s", Device.CPU)
    assert "PyTorch con CUDA" in choice.skipped[0][1]


def test_nothing_installed_proposes_best_usable_download() -> None:
    choice = choose(facts(installed=frozenset()))
    assert choice.model.id == "htdemucs_6s" and choice.device is Device.CPU
    assert "scaricato" in choice.reason
    gpu_choice = choose(facts(**RTX, installed=frozenset()))  # type: ignore[arg-type]
    assert gpu_choice.model.id == "bs_roformer_sw"


def test_device_preference_cpu_on_gpu_machine() -> None:
    choice = choose(facts(**RTX), device_pref="cpu")  # type: ignore[arg-type]
    assert (choice.model.id, choice.device) == ("htdemucs_6s", Device.CPU)


def test_device_preference_nvidia_without_gpu_errors() -> None:
    with pytest.raises(AppError) as err:
        choose(facts(), device_pref="nvidia")
    assert err.value.code == "gpu_unavailable"


def test_profile_constraints_are_respected() -> None:
    light = choose(facts(**RTX), profile=Profile.LIGHT)  # type: ignore[arg-type]
    assert (light.model.id, light.device) == ("htdemucs_6s", Device.CUDA)
    best = choose(facts(), profile=Profile.MAX)  # MAX su un PC senza GPU
    assert best.model.id == "htdemucs_6s" and best.note and "profilo" in best.note


# ------------------------------------------------------------------- fallback


def test_fallback_after_gpu_failure() -> None:
    first = frozenset({("bs_roformer_sw", Device.CUDA)})
    nxt = choose(facts(**RTX), exclude=first)  # type: ignore[arg-type]
    assert (nxt.model.id, nxt.device) == ("htdemucs_6s", Device.CUDA)
    both = first | {("htdemucs_6s", Device.CUDA)}
    last = choose(facts(**RTX), exclude=both)  # type: ignore[arg-type]
    assert (last.model.id, last.device) == ("htdemucs_6s", Device.CPU)
    with pytest.raises(AppError) as err:
        choose(facts(), exclude=frozenset({("htdemucs_6s", Device.CPU)}))
    assert err.value.code == "separation_unavailable"


# -------------------------------------------------------------- scelta manuale


def test_manual_choice_and_warnings() -> None:
    slow = choose(facts(), model_pref="bs_roformer_sw")
    assert not slow.automatic and slow.device is Device.CPU
    assert "molto lento" in slow.reason
    with pytest.raises(AppError) as err:
        choose(facts(ram_gb=4), model_pref="bs_roformer_sw")
    assert err.value.code == "model_unusable" and "RAM" in err.value.message
    with pytest.raises(AppError) as err:
        choose(facts(), model_pref="sconosciuto")
    assert err.value.code == "model_not_found"


def test_candidates_report_reasons_and_licence() -> None:
    cands = {c.model.id: c for c in candidates_for(facts(cuda=True, gpu="GTX", vram_gb=4))}
    assert cands["bs_roformer_sw"].usable and cands["bs_roformer_sw"].device is Device.CPU
    assert "molto lento" in (cands["bs_roformer_sw"].reason or "")
    assert not cands["bs_roformer_sw"].model.commercial_use
    only_gpu = {c.model.id: c for c in candidates_for(facts(), "nvidia")}
    assert not only_gpu["htdemucs_6s"].usable
    assert only_gpu["htdemucs_6s"].reason == "Nessuna GPU NVIDIA rilevata"


def test_catalog_is_six_stem_and_ranked() -> None:
    assert all(m.stems == 6 for m in MODELS.values())
    assert MODELS["bs_roformer_sw"].quality_rank > MODELS["htdemucs_6s"].quality_rank
    assert MODELS["htdemucs_6s"].auto_on_cpu and not MODELS["bs_roformer_sw"].auto_on_cpu


def test_setup_auto_selection() -> None:
    assert [m.id for m in auto_selection(False, 0)] == ["htdemucs_6s"]
    assert [m.id for m in auto_selection(True, 6144)] == ["htdemucs_6s"]
    assert [m.id for m in auto_selection(True, 12288)] == ["bs_roformer_sw", "htdemucs_6s"]


def test_legacy_profiles_unchanged() -> None:
    rt = RuntimeInfo(torch_version="2.14.1+cpu", separator_installed=True)
    assert recommend(build_profiles([], rt)) is Profile.LIGHT


# ------------------------------------------------------------------ integrità


def _fake_model(data_dir: Path, content: bytes = b"pesi") -> dict[str, str]:
    directory = models_dir(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    spec = MODELS["htdemucs_6s"]
    for name in spec.files:
        (directory / name).write_bytes(content)
    (directory / DOWNLOAD_CHECKS).write_text("{}", encoding="utf-8")
    return {name: sha256_of(directory / name) for name in spec.files}


def test_corrupted_files_detected(tmp_path: Path) -> None:
    spec = MODELS["htdemucs_6s"]
    sums = _fake_model(tmp_path)
    assert is_installed(spec, tmp_path)
    assert corrupted_files(spec, tmp_path, sums) == []
    (models_dir(tmp_path) / spec.files[1]).write_bytes(b"troncato")
    assert corrupted_files(spec, tmp_path, sums) == [spec.files[1]]
    assert corrupted_files(spec, tmp_path, {}) == []  # nessun checksum pubblicato


def test_missing_download_checks_means_not_installed(tmp_path: Path) -> None:
    _fake_model(tmp_path)
    (models_dir(tmp_path) / DOWNLOAD_CHECKS).unlink()
    assert not is_installed(MODELS["htdemucs_6s"], tmp_path)


def test_child_errors_are_classified() -> None:
    assert _classify(RuntimeError("CUDA out of memory. Tried"), download=False)["code"] == (
        "vram_insufficient"
    )
    assert _classify(RuntimeError("does not match its published SHA-256"), download=True)[
        "code"
    ] == ("model_corrupt")
    assert _classify(RuntimeError("timeout"), download=True)["code"] == "model_download_failed"
    assert _classify(RuntimeError("boom"), download=False)["code"] == "separation_failed"


# ------------------------------------------------------- fallback nel job reale


class FakeCtx:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.messages: list[str] = []

    def stage(self, status: Any, phase: str, message: str | None = None) -> None:
        self.messages.append(message or "")

    def progress(self, *a: Any, **k: Any) -> None:
        pass

    def check(self) -> None:
        pass


def _hardware(gpus: list[GpuInfo], cuda: bool) -> HardwareInfo:
    rt = RuntimeInfo(torch_version="x", torch_cuda=cuda, separator_installed=True)
    profiles = build_profiles(gpus, rt)
    return HardwareInfo("cpu", 8, 32.0, gpus, rt, profiles, recommend(profiles))


RTX_HW = _hardware([GpuInfo("NVIDIA GeForce RTX 3080 Ti", 12288, "580")], cuda=True)


def _install_both(data_dir: Path) -> None:
    directory = models_dir(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    for spec in MODELS.values():
        for name in spec.files:
            (directory / name).write_bytes(b"x")
    (directory / DOWNLOAD_CHECKS).write_text("{}", encoding="utf-8")


def test_job_falls_back_on_vram_error(
    settings: Settings, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_both(settings.data_dir)
    monkeypatch.setattr(sep_jobs, "detect", lambda refresh=False: RTX_HW)
    monkeypatch.setattr(sep_jobs, "corrupted_files", lambda spec, data_dir: [])
    calls: list[tuple[str, Device]] = []

    def fake_separate(_s: Any, _c: Any, spec: Any, device: Device, *rest: Any) -> dict[str, Any]:
        calls.append((spec.id, device))
        if spec.id == "bs_roformer_sw":
            raise AppError("vram_insufficient", "Memoria della GPU (VRAM) insufficiente.")
        return {"files": {}, "elapsed_s": 1.0}

    monkeypatch.setattr(sep_jobs, "_separate", fake_separate)
    ctx = FakeCtx({})
    plan = sep_jobs._plan_dict(settings, db, 60.0, ctx.payload)
    assert plan["model_id"] == "bs_roformer_sw" and plan["automatic"]
    out = sep_jobs._separate_with_fallback(
        settings,
        db,
        ctx,  # type: ignore[arg-type]
        plan,
        Path("mix.flac"),
        Path("work"),
        60.0,
    )
    assert calls == [("bs_roformer_sw", Device.CUDA), ("htdemucs_6s", Device.CUDA)]
    assert out["model_id"] == "htdemucs_6s" and out["device"] == "cuda"
    assert "non riuscito" in out["fallback_notes"][0]


def test_manual_choice_does_not_fall_back(
    settings: Settings, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_both(settings.data_dir)
    monkeypatch.setattr(sep_jobs, "detect", lambda refresh=False: RTX_HW)
    monkeypatch.setattr(sep_jobs, "corrupted_files", lambda spec, data_dir: [])

    def failing(*a: Any) -> dict[str, Any]:
        raise AppError("vram_insufficient", "VRAM insufficiente.")

    monkeypatch.setattr(sep_jobs, "_separate", failing)
    ctx = FakeCtx({"model": "bs_roformer_sw"})
    plan = sep_jobs._plan_dict(settings, db, 60.0, ctx.payload)
    assert not plan["automatic"]
    with pytest.raises(AppError) as err:
        sep_jobs._separate_with_fallback(
            settings,
            db,
            ctx,  # type: ignore[arg-type]
            plan,
            Path("m"),
            Path("w"),
            60.0,
        )
    assert err.value.code == "vram_insufficient"


def test_corrupt_model_is_reported_without_download(
    settings: Settings, db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_both(settings.data_dir)
    monkeypatch.setattr(sep_jobs, "corrupted_files", lambda spec, data_dir: list(spec.files[:1]))
    ctx = FakeCtx({})
    with pytest.raises(JobError) as err:
        sep_jobs._ensure_model(settings, ctx, MODELS["htdemucs_6s"])  # type: ignore[arg-type]
    assert err.value.code == "model_corrupt"
    assert err.value.detail == {"model_id": "htdemucs_6s", "files": ["htdemucs_6s.yaml"]}


def test_missing_model_requires_confirmation(settings: Settings) -> None:
    ctx = FakeCtx({})
    with pytest.raises(JobError) as err:
        sep_jobs._ensure_model(settings, ctx, MODELS["bs_roformer_sw"])  # type: ignore[arg-type]
    assert err.value.code == "model_missing" and err.value.detail["size_mb"] == 668


# ------------------------------------------------------------------------ API


def test_api_choice_and_preferences(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_both(settings.data_dir)
    monkeypatch.setattr(sep_jobs, "detect", lambda refresh=False: RTX_HW)
    auto = client.get("/api/system/separation-choice").json()
    assert auto["model_id"] == "bs_roformer_sw" and auto["automatic"] is True
    assert auto["model_commercial_use"] is False and auto["reason"]
    assert {c["id"] for c in auto["candidates"]} == {"htdemucs_6s", "bs_roformer_sw"}

    manual = client.get(
        "/api/system/separation-choice", params={"model": "htdemucs_6s", "device": "cpu"}
    ).json()
    assert manual["model_id"] == "htdemucs_6s" and manual["device"] == "cpu"
    assert manual["automatic"] is False

    bad = client.get("/api/system/separation-choice", params={"model": "nessuno"})
    assert bad.status_code >= 400 and bad.json()["code"] == "model_not_found"

    prefs = client.get("/api/settings/processing").json()
    assert prefs["separation_model"] == "auto"
    saved = client.put(
        "/api/settings/processing", json={**prefs, "separation_model": "htdemucs_6s"}
    ).json()
    assert saved["separation_model"] == "htdemucs_6s"
    assert client.get("/api/system/separation-choice").json()["model_id"] == "htdemucs_6s"
    rejected = client.put("/api/settings/processing", json={**prefs, "separation_model": "x"})
    assert rejected.status_code == 422

    models = {m["id"]: m for m in client.get("/api/models").json()}
    assert models["bs_roformer_sw"]["quality_rank"] == 20
    assert models["whisper_small"]["kind"] == "whisper"


def test_stale_saved_model_falls_back_to_auto(settings: Settings, db: Database) -> None:
    from app.db.models import UserPreference
    from app.preferences import load

    with db.session() as s:
        s.add(UserPreference(key="separation_model", value="modello_rimosso"))
    assert load(db, settings).separation_model == "auto"
