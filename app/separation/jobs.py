"""Job ``separate`` (6 stem) e ``download_model``.

Separazione, fasi con checkpoint:
    model     scarica il modello se manca (solo se l'utente l'ha confermato)
    separate  esegue audio-separator in un processo figlio terminabile
    save      sposta gli stem in data/stems/<id>/<tipo>.flac, li registra e
              accoda la nuova analisi (gli accordi useranno il mix senza voce e batteria)
"""

from __future__ import annotations

import importlib.util
import logging
import shutil
import time
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from app.config import Settings
from app.db.models import (
    AssetKind,
    AudioAsset,
    Job,
    JobStatus,
    Song,
    SongStatus,
    Stem,
    StemStatus,
    StemType,
    TimingSample,
)
from app.db.session import Database
from app.errors import AppError
from app.hardware import Device, HardwareInfo, Profile, detect
from app.importing.service import ANALYZE, DOWNLOAD_MODEL, SEPARATE
from app.preferences import load as load_prefs
from app.separation.models import (
    DEFAULT_RATIOS,
    MODELS,
    ModelSpec,
    corrupted_files,
    installed_ids,
    is_installed,
    models_dir,
)
from app.separation.runner import run_child
from app.separation.selection import Candidate, Facts, choose
from app.storage.files import Storage, remove_tree
from app.worker.context import JobContext, JobError
from app.worker.registry import HandlerRegistry

log = logging.getLogger(__name__)

_STEM_MARKERS = {t: f"({t.value})" for t in StemType}


@dataclass(frozen=True)
class SeparationPlan:
    model: ModelSpec
    device: Device
    profile: Profile
    model_installed: bool
    eta_s: float | None
    note: str | None
    automatic: bool = True
    reason: str = ""
    candidates: list[Candidate] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def _ffmpeg_dirs(settings: Settings) -> list[Path]:
    ffmpeg = settings.resolve_ffmpeg()
    return [ffmpeg.parent] if ffmpeg is not None else []


def runtime_installed() -> bool:
    return importlib.util.find_spec("audio_separator") is not None


def _profile_constraint(wanted: str, hw: HardwareInfo) -> tuple[Profile | None, str | None]:
    """Profilo salvato → vincolo sui modelli (``None`` = nessun vincolo)."""
    if wanted == "auto":
        return None, None
    profile = Profile(wanted)
    info = next((p for p in hw.profiles if p.id is profile), None)
    if info is not None and not info.available and profile is not Profile.MAX:
        return None, f"Profilo «{info.label}» non disponibile su questo PC: scelta automatica."
    return profile, None


def plan_separation(
    settings: Settings,
    db: Database,
    duration_s: float | None,
    *,
    device: str | None = None,
    profile: str | None = None,
    model: str | None = None,
    exclude: frozenset[tuple[str, Device]] = frozenset(),
) -> SeparationPlan:
    """Sceglie modello e dispositivo da preferenze, hardware ed eventuali scelte del job."""
    if not runtime_installed():
        raise AppError(
            "separation_runtime_missing",
            "Il runtime di separazione non è installato: riesegui setup.ps1.",
        )
    prefs = load_prefs(db, settings)
    hw = detect()
    facts = Facts.from_hardware(hw, installed_ids(settings.data_dir))
    model_pref = model or prefs.separation_model
    constraint, note = _profile_constraint(profile or prefs.profile, hw)
    choice = choose(
        facts,
        model_pref=model_pref,
        device_pref=device or prefs.device.value,
        profile=constraint,
        exclude=exclude,
    )
    ratio = measured_ratio(db, choice.model.id, choice.device)
    return SeparationPlan(
        model=choice.model,
        device=choice.device,
        profile=Profile.LIGHT if Profile.LIGHT in choice.model.profiles else Profile.MAX,
        model_installed=is_installed(choice.model, settings.data_dir),
        eta_s=ratio * duration_s if duration_s else None,
        note=choice.note or note,
        automatic=choice.automatic,
        reason=choice.reason,
        candidates=choice.candidates,
        skipped=choice.skipped,
    )


def measured_ratio(db: Database, model_id: str, device: Device) -> float:
    with db.read_session() as s:
        rows = list(
            s.execute(
                select(TimingSample.elapsed_s, TimingSample.audio_duration_s)
                .where(
                    TimingSample.phase == "separate",
                    TimingSample.device == device.value,
                    TimingSample.model == model_id,
                )
                .order_by(TimingSample.id.desc())
                .limit(10)
            )
        )
    values = [e / d for e, d in rows if d > 0]
    if values:
        return sum(values) / len(values)
    return DEFAULT_RATIOS.get((model_id, device), 1.0)


def register(registry: HandlerRegistry, settings: Settings, db: Database) -> None:
    registry.register(SEPARATE, JobStatus.SEPARATING, partial(run_separation, settings, db))
    registry.register(DOWNLOAD_MODEL, JobStatus.DOWNLOADING, partial(run_download, settings, db))


# ------------------------------------------------------------------ download


def _download(
    settings: Settings, ctx: JobContext, spec: ModelSpec, span: tuple[float, float]
) -> None:
    start, end = span
    run_child(
        [
            "download",
            "--model-file",
            spec.filename,
            "--model-dir",
            str(models_dir(settings.data_dir)),
        ],
        cpu_only=True,
        on_progress=lambda f: ctx.progress(start + (end - start) * f),
        should_stop=ctx.check,
        path_prepend=_ffmpeg_dirs(settings),
    )
    if not is_installed(spec, settings.data_dir):
        raise JobError("model_download_failed", f"Download del modello {spec.label} incompleto.")


def run_download(settings: Settings, db: Database, ctx: JobContext) -> None:
    from app.lyrics.models import WHISPER_MODELS, whisper_dir, whisper_installed

    whisper = WHISPER_MODELS.get(str(ctx.payload.get("model_id")))
    if whisper is not None:
        if whisper_installed(whisper, settings.data_dir):
            return
        ctx.stage(
            JobStatus.DOWNLOADING,
            "download",
            f"Download di {whisper.label} (~{whisper.size_mb} MB)",
        )
        run_child(
            [
                "download",
                "--alias",
                whisper.alias,
                "--model-dir",
                str(whisper_dir(settings.data_dir, whisper)),
                "--expected-mb",
                str(whisper.size_mb),
            ],
            cpu_only=True,
            on_progress=lambda f: ctx.progress(f),
            should_stop=ctx.check,
            module="app.lyrics.runner",
        )
        if not whisper_installed(whisper, settings.data_dir):
            raise JobError("model_download_failed", f"Download di {whisper.label} incompleto.")
        return
    spec = MODELS.get(str(ctx.payload.get("model_id")))
    if spec is None:
        raise JobError("model_not_found", "Modello sconosciuto.")
    if is_installed(spec, settings.data_dir):
        return
    ctx.stage(JobStatus.DOWNLOADING, "download", f"Download di {spec.label} (~{spec.size_mb} MB)")
    _download(settings, ctx, spec, (0.0, 1.0))


# ---------------------------------------------------------------- separazione


def run_separation(settings: Settings, db: Database, ctx: JobContext) -> None:
    song_id = ctx.song_id
    if song_id is None:
        raise JobError("invalid_job", "Job di separazione senza brano.")
    storage = Storage(settings.data_dir)
    mix, duration = _mix(db, storage, song_id)
    _set_status(db, song_id, SongStatus.PROCESSING)

    plan_data: dict[str, Any] = ctx.run_phase(
        "plan",
        lambda: _plan_dict(settings, db, duration, ctx.payload),
    )
    log.info("modello di separazione scelto", extra={"song_id": song_id, **plan_data})

    work = storage.root / "stems" / song_id / "_work"
    outputs: dict[str, Any] = ctx.run_phase(
        "separate",
        lambda: _separate_with_fallback(settings, db, ctx, plan_data, mix, work, duration),
    )
    spec = MODELS[str(outputs.get("model_id", plan_data["model_id"]))]
    device = Device(str(outputs.get("device", plan_data["device"])))

    ctx.stage(JobStatus.SEPARATING, "save", "Salvataggio degli stem")
    ctx.run_phase("save", lambda: _save(db, storage, song_id, spec, outputs, work))
    _record_timing(db, spec.id, device, duration, float(outputs["elapsed_s"]))

    if ctx.payload.get("reanalyze", True):
        with db.session() as s:
            s.add(Job(kind=ANALYZE, song_id=song_id, payload={}, checkpoint={}, message="In coda"))
    else:
        _set_status(db, song_id, SongStatus.READY)
    ctx.progress(1.0, eta_s=0)


def _plan_dict(
    settings: Settings, db: Database, duration: float, payload: dict[str, Any]
) -> dict[str, Any]:
    plan = plan_separation(
        settings,
        db,
        duration,
        device=payload.get("device"),
        profile=payload.get("profile"),
        model=payload.get("model"),
    )
    return {
        "model_id": plan.model.id,
        "device": plan.device.value,
        "eta_s": plan.eta_s,
        "automatic": plan.automatic,
        "reason": plan.reason,
        "skipped": [list(x) for x in plan.skipped],
    }


FALLBACK_CODES = frozenset({"vram_insufficient", "out_of_memory", "model_corrupt"})
"""Errori per cui la scelta automatica prova il modello o dispositivo successivo."""
MAX_FALLBACKS = 2


def _ensure_model(settings: Settings, ctx: JobContext, spec: ModelSpec) -> None:
    """Il modello deve essere installato e integro; si scarica solo se l'utente ha confermato."""
    allow = bool(ctx.payload.get("allow_download"))
    if not is_installed(spec, settings.data_dir):
        if not allow:
            raise JobError(
                "model_missing",
                f"Il modello {spec.label} (~{spec.size_mb} MB) non è installato.",
                {"model_id": spec.id, "size_mb": spec.size_mb},
            )
        ctx.stage(JobStatus.DOWNLOADING, "model", f"Download di {spec.label} (~{spec.size_mb} MB)")
        _download(settings, ctx, spec, (0.0, 0.2))
    ctx.stage(JobStatus.SEPARATING, "model", f"Verifica del modello {spec.label}")
    bad = corrupted_files(spec, settings.data_dir)
    if not bad:
        return
    if not allow:
        raise JobError(
            "model_corrupt",
            f"I file del modello {spec.label} sono danneggiati (SHA-256 diverso da quello "
            "pubblicato): scaricalo di nuovo dalle Impostazioni o con setup.ps1 -Models.",
            {"model_id": spec.id, "files": bad},
        )
    directory = models_dir(settings.data_dir)
    for name in bad:
        (directory / name).unlink(missing_ok=True)
    ctx.stage(JobStatus.DOWNLOADING, "model", f"Nuovo download di {spec.label}")
    _download(settings, ctx, spec, (0.0, 0.2))
    if corrupted_files(spec, settings.data_dir):
        raise JobError(
            "model_corrupt",
            f"Il modello {spec.label} risulta ancora danneggiato dopo il download.",
            {"model_id": spec.id},
        )


def _separate_with_fallback(
    settings: Settings,
    db: Database,
    ctx: JobContext,
    plan_data: dict[str, Any],
    mix: Path,
    work: Path,
    duration: float,
) -> dict[str, Any]:
    spec = MODELS[str(plan_data["model_id"])]
    device = Device(str(plan_data["device"]))
    eta: float | None = plan_data.get("eta_s")
    excluded: set[tuple[str, Device]] = set()
    notes: list[str] = []
    while True:
        try:
            _ensure_model(settings, ctx, spec)
            ctx.stage(
                JobStatus.SEPARATING,
                "separate",
                f"Separazione in 6 stem con {spec.label} "
                f"({'GPU' if device is Device.CUDA else 'CPU'})",
            )
            out = _separate(settings, ctx, spec, device, mix, work, eta)
        except AppError as exc:
            if (
                not plan_data.get("automatic")
                or exc.code not in FALLBACK_CODES
                or len(excluded) >= MAX_FALLBACKS
            ):
                raise
            excluded.add((spec.id, device))
            try:
                nxt = plan_separation(
                    settings,
                    db,
                    duration,
                    device=ctx.payload.get("device"),
                    profile=ctx.payload.get("profile"),
                    exclude=frozenset(excluded),
                )
            except AppError:
                raise exc from None
            if not nxt.model_installed or (nxt.model.id, nxt.device) in excluded:
                raise exc from None  # nessun download a sorpresa durante il fallback
            note = (
                f"{spec.label} ({device.value}) non riuscito: {exc.message} "
                f"Uso {nxt.model.label} ({nxt.device.value})."
            )
            log.warning(
                "fallback della separazione",
                extra={
                    "failed_model": spec.id,
                    "failed_device": device.value,
                    "code": exc.code,
                    "next_model": nxt.model.id,
                    "next_device": nxt.device.value,
                },
            )
            notes.append(note)
            ctx.stage(JobStatus.SEPARATING, "separate", note)
            spec, device, eta = nxt.model, nxt.device, nxt.eta_s
            continue
        out.update(model_id=spec.id, device=device.value, fallback_notes=notes)
        return out


def _separate(
    settings: Settings,
    ctx: JobContext,
    spec: ModelSpec,
    device: Device,
    mix: Path,
    work: Path,
    eta: float | None,
) -> dict[str, Any]:
    remove_tree(work)
    work.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    seen_real = {"value": False}

    def on_progress(fraction: float) -> None:
        seen_real["value"] = True
        elapsed = time.monotonic() - started
        remaining = elapsed / fraction * (1 - fraction) if fraction > 0.02 else eta
        ctx.progress(0.2 + 0.75 * fraction, eta_s=remaining)

    def tick() -> None:
        ctx.check()
        if not seen_real["value"] and eta:
            elapsed = time.monotonic() - started
            ctx.progress(0.2 + 0.75 * min(elapsed / eta, 0.95), eta_s=max(eta - elapsed, 0))

    result = run_child(
        [
            "separate",
            "--model-file",
            spec.filename,
            "--model-dir",
            str(models_dir(settings.data_dir)),
            "--input",
            str(mix),
            "--output-dir",
            str(work),
        ],
        cpu_only=device is Device.CPU,
        on_progress=on_progress,
        should_stop=tick,
        cpu_threads=settings.cpu_threads,
        path_prepend=_ffmpeg_dirs(settings),
    )
    if device is Device.CUDA and not result.get("cuda"):
        log.warning("separazione richiesta su GPU ma eseguita su CPU")
    files: dict[str, str] = {}
    for name in result.get("files", []):
        lower = Path(name).name.lower()
        for stem_type, marker in _STEM_MARKERS.items():
            if marker in lower:
                files[stem_type.value] = str(name)
    missing = [t.value for t in StemType if t.value not in files]
    if missing:
        raise JobError(
            "separation_incomplete",
            f"Il modello non ha prodotto tutti gli stem (mancano: {', '.join(missing)}).",
        )
    return {"files": files, "elapsed_s": time.monotonic() - started}


def _save(
    db: Database,
    storage: Storage,
    song_id: str,
    spec: ModelSpec,
    outputs: dict[str, Any],
    work: Path,
) -> dict[str, Any]:
    target = storage.root / "stems" / song_id
    rows: list[Stem] = []
    for stem_type in StemType:
        src = Path(outputs["files"][stem_type.value])
        dst = target / f"{stem_type.value}.flac"
        if src.is_file():
            shutil.move(str(src), dst)
        if not dst.is_file():
            raise JobError("separation_incomplete", f"Stem mancante: {stem_type.value}")
        rows.append(
            Stem(
                song_id=song_id,
                type=stem_type,
                path=storage.to_relative(dst),
                format="flac",
                status=StemStatus.READY,
                model=spec.id,
                size_bytes=dst.stat().st_size,
            )
        )
    with db.session() as s:
        if s.get(Song, song_id) is None:
            raise JobError("song_not_found", "Il brano è stato eliminato durante la separazione.")
        s.execute(delete(Stem).where(Stem.song_id == song_id))
        s.add_all(rows)
    remove_tree(work)
    return {"saved": len(rows)}


def _mix(db: Database, storage: Storage, song_id: str) -> tuple[Path, float]:
    with db.read_session() as s:
        asset = s.scalars(
            select(AudioAsset).where(
                AudioAsset.song_id == song_id, AudioAsset.kind == AssetKind.NORMALIZED
            )
        ).first()
    if asset is None:
        raise JobError("audio_missing", "Manca l'audio normalizzato: reimporta il brano.")
    path = storage.to_absolute(asset.path)
    if not path.is_file():
        raise JobError("audio_missing", "Il file audio del brano non è più disponibile.")
    return path, float(asset.duration_s or 0.0)


def _record_timing(
    db: Database, model_id: str, device: Device, duration: float, elapsed: float
) -> None:
    if duration <= 0 or elapsed <= 0:
        return
    with db.session() as s:
        s.add(
            TimingSample(
                phase="separate",
                device=device.value,
                model=model_id,
                audio_duration_s=duration,
                elapsed_s=elapsed,
            )
        )


def _set_status(db: Database, song_id: str, status: SongStatus) -> None:
    with db.session() as s:
        song = s.get(Song, song_id)
        if song is not None:
            song.status = status
