"""Scelta del modello di separazione: automatica (il migliore utilizzabile) o manuale.

Funzioni pure su ``Facts`` (hardware già rilevato e modelli installati): i test le
esercitano con hardware simulato, senza GPU.

Regole della scelta automatica, in ordine di ``quality_rank`` decrescente:
- il modello deve essere installato (setup.ps1 -Models), altrimenti si passa al successivo;
- su GPU servono PyTorch con CUDA e almeno ``min_vram_mb`` di VRAM;
- su CPU si considerano solo i modelli con ``auto_on_cpu`` (BS-RoFormer SW è troppo lento)
  e con RAM sufficiente;
- se nessun modello installato è utilizzabile, si propone il migliore utilizzabile da
  scaricare (con conferma esplicita dell'utente).
Il profilo salvato (light/max) restringe la scelta ai suoi modelli; una scelta manuale
del modello prevale sul profilo.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.errors import AppError
from app.hardware import Device, HardwareInfo, Profile
from app.separation.models import MODELS, ModelSpec, by_quality

log = logging.getLogger(__name__)

AUTO = "auto"


@dataclass(frozen=True)
class Facts:
    cuda_ready: bool
    gpu_name: str | None
    vram_mb: int
    ram_gb: float | None
    cpu_cores: int
    installed: frozenset[str]

    @classmethod
    def from_hardware(cls, hw: HardwareInfo, installed: Iterable[str]) -> Facts:
        best = max(hw.gpus, key=lambda g: g.vram_mb or 0, default=None)
        return cls(
            cuda_ready=hw.cuda_ready,
            gpu_name=best.name if best else None,
            vram_mb=(best.vram_mb or 0) if best else 0,
            ram_gb=hw.ram_gb,
            cpu_cores=hw.cpu_cores,
            installed=frozenset(installed),
        )


@dataclass(frozen=True)
class Candidate:
    model: ModelSpec
    device: Device | None
    """Dispositivo su cui girerebbe; ``None`` se non utilizzabile su questo hardware."""
    installed: bool
    usable: bool
    """Utilizzabile su questo hardware (anche se va ancora scaricato)."""
    reason: str | None
    """Perché non è utilizzabile o non installato, oppure un avviso (es. lento su CPU)."""


@dataclass(frozen=True)
class Choice:
    model: ModelSpec
    device: Device
    automatic: bool
    reason: str
    """«Verrà usato X perché Y» (senza il nome del modello)."""
    candidates: list[Candidate]
    skipped: list[tuple[str, str]] = field(default_factory=list)
    """Modelli migliori scartati dalla scelta automatica, con il motivo."""
    note: str | None = None


def _gb(mb: int) -> str:
    return f"{mb / 1024:.0f} GB"


def cuda_problem(spec: ModelSpec, facts: Facts) -> str | None:
    if Device.CUDA not in spec.devices:
        return "Non supporta la GPU"
    if facts.gpu_name is None:
        return "Nessuna GPU NVIDIA rilevata"
    if not facts.cuda_ready:
        return "PyTorch con CUDA non installato: riesegui setup.ps1 -Runtime nvidia"
    if facts.vram_mb < spec.min_vram_mb:
        return (
            f"Servono almeno {_gb(spec.min_vram_mb)} di VRAM "
            f"(rilevati {_gb(facts.vram_mb)} su {facts.gpu_name})"
        )
    return None


def cpu_problem(spec: ModelSpec, facts: Facts, *, automatic: bool) -> str | None:
    if Device.CPU not in spec.devices:
        return "Non può girare su CPU"
    if spec.min_ram_gb is not None and facts.ram_gb is not None and facts.ram_gb < spec.min_ram_gb:
        return f"Servono almeno {spec.min_ram_gb:.0f} GB di RAM (rilevati {facts.ram_gb:.0f} GB)"
    if automatic and not spec.auto_on_cpu:
        return "Su CPU è troppo lento per la scelta automatica (puoi sceglierlo a mano)"
    return None


def evaluate(spec: ModelSpec, facts: Facts, device_pref: str, *, automatic: bool) -> Candidate:
    """Dove girerebbe ``spec`` con la preferenza di dispositivo data, o perché non può."""
    installed = spec.id in facts.installed
    gpu = cuda_problem(spec, facts)
    device: Device | None
    problem: str | None
    warning: str | None
    if device_pref == "nvidia":
        device, problem, warning = (None, gpu, None) if gpu else (Device.CUDA, None, None)
    else:
        cpu = cpu_problem(spec, facts, automatic=automatic)
        if device_pref != "cpu" and gpu is None:
            device, problem, warning = Device.CUDA, None, None
        elif cpu is None:
            device, problem = Device.CPU, None
            warning = None
            if not spec.auto_on_cpu:
                why = f" ({gpu[0].lower()}{gpu[1:]})" if device_pref != "cpu" and gpu else ""
                warning = f"Su CPU è molto lento{why}"
        else:
            device = None
            problem = cpu if device_pref == "cpu" or gpu is None else f"{gpu}. {cpu}"
            warning = None
    if problem is not None:
        return Candidate(spec, None, installed, False, problem)
    if not installed:
        return Candidate(spec, device, False, True, "Non installato")
    return Candidate(spec, device, True, True, warning)


def _profile_models(profile: Profile | None) -> list[ModelSpec]:
    models = by_quality()
    if profile is None:
        return models
    return [m for m in models if profile in m.profiles]


def _hardware_phrase(device: Device, facts: Facts) -> str:
    if device is Device.CUDA:
        return f"la GPU {facts.gpu_name} ({_gb(facts.vram_mb)} di VRAM) lo supporta"
    return "si usa la CPU"


def choose(
    facts: Facts,
    *,
    model_pref: str = AUTO,
    device_pref: str = AUTO,
    profile: Profile | None = None,
    exclude: frozenset[tuple[str, Device]] = frozenset(),
) -> Choice:
    """Sceglie modello e dispositivo. ``exclude`` toglie coppie già fallite (fallback).

    Solleva ``AppError`` se non c'è nessuna possibilità (es. solo GPU richiesta ma assente).
    """
    if device_pref == "nvidia" and not facts.cuda_ready:
        raise AppError(
            "gpu_unavailable",
            "GPU NVIDIA non disponibile: controlla il driver o scegli Solo CPU.",
        )
    all_candidates = candidates_for(facts, device_pref)

    if model_pref != AUTO:
        return _manual(facts, model_pref, device_pref, all_candidates)

    pool = _profile_models(profile)
    note = None
    choice = _auto(facts, pool, device_pref, exclude, all_candidates)
    if choice is None and profile is not None:
        note = (
            f"Il profilo «{profile.value}» non è utilizzabile su questo PC: "
            "scelgo il miglior modello disponibile."
        )
        choice = _auto(facts, by_quality(), device_pref, exclude, all_candidates)
    if choice is None:
        raise AppError(
            "separation_unavailable",
            "Nessun modello di separazione utilizzabile su questo PC.",
            {"candidates": {c.model.id: c.reason for c in all_candidates}},
        )
    if note:
        choice = Choice(
            choice.model,
            choice.device,
            True,
            choice.reason,
            choice.candidates,
            choice.skipped,
            note,
        )
    log.info(
        "scelta automatica del modello di separazione",
        extra={
            "model": choice.model.id,
            "device": choice.device.value,
            "reason": choice.reason,
            "skipped": choice.skipped,
        },
    )
    return choice


def _auto(
    facts: Facts,
    pool: list[ModelSpec],
    device_pref: str,
    exclude: frozenset[tuple[str, Device]],
    all_candidates: list[Candidate],
) -> Choice | None:
    skipped: list[tuple[str, str]] = []
    first_usable: Candidate | None = None
    for spec in pool:
        cand = evaluate(spec, facts, device_pref, automatic=True)
        gpu_failed = (spec.id, Device.CUDA) in exclude and cand.device is Device.CUDA
        if gpu_failed and device_pref != "nvidia":
            cand = evaluate(spec, facts, "cpu", automatic=True)  # stesso modello, sulla CPU
        if cand.usable and cand.device is not None and (spec.id, cand.device) in exclude:
            skipped.append((spec.id, "Non riuscito al tentativo precedente"))
            continue
        if not cand.usable:
            skipped.append((spec.id, cand.reason or "Non utilizzabile"))
            continue
        if first_usable is None:
            first_usable = cand
        if not cand.installed:
            skipped.append((spec.id, "Non installato"))
            continue
        assert cand.device is not None
        return Choice(
            spec,
            cand.device,
            True,
            _auto_reason(spec, cand.device, facts, skipped),
            all_candidates,
            skipped,
        )
    if first_usable is None or first_usable.device is None:
        return None
    # Nessun modello utilizzabile è installato: si propone il migliore, da scaricare.
    return Choice(
        first_usable.model,
        first_usable.device,
        True,
        "nessun modello utilizzabile è installato: va scaricato prima di separare",
        all_candidates,
        skipped,
    )


def _auto_reason(
    spec: ModelSpec, device: Device, facts: Facts, skipped: list[tuple[str, str]]
) -> str:
    hardware = _hardware_phrase(device, facts)
    if not skipped:
        return f"è il modello di qualità più alta e {hardware}"
    better_id, why = skipped[0]
    better = MODELS[better_id].label
    return f"{better} non è utilizzabile ({why[0].lower()}{why[1:]}); {hardware}"


def _manual(
    facts: Facts, model_id: str, device_pref: str, all_candidates: list[Candidate]
) -> Choice:
    spec = MODELS.get(model_id)
    if spec is None:
        raise AppError(
            "model_not_found",
            "Il modello di separazione scelto non esiste più: torna su «Automatico».",
            {"model_id": model_id},
        )
    cand = evaluate(spec, facts, device_pref, automatic=False)
    if not cand.usable or cand.device is None:
        raise AppError(
            "model_unusable",
            f"{spec.label} non è utilizzabile su questo PC: {cand.reason}.",
            {"model_id": spec.id, "reason": cand.reason},
        )
    reason = f"scelto a mano; {_hardware_phrase(cand.device, facts)}"
    if cand.reason and cand.installed:
        reason += f" ({cand.reason[0].lower()}{cand.reason[1:]})"
    return Choice(spec, cand.device, False, reason, all_candidates)


def candidates_for(facts: Facts, device_pref: str = AUTO) -> list[Candidate]:
    """Stato di ogni modello per il selettore manuale (dal migliore)."""
    return [evaluate(m, facts, device_pref, automatic=False) for m in by_quality()]
