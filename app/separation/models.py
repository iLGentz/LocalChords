"""Catalogo dei modelli di separazione e loro stato su disco.

I file stanno in ``data/models/separation/``. ``setup.ps1 -Models`` li installa
(``python -m app.separation.install``): durante l'uso non si scarica nulla senza conferma.
Dal catalogo di audio-separator sono inclusi solo i modelli che producono i 6 stem del
mixer (vedi docs/DECISIONI.md, "Catalogo dei modelli di separazione").
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from app.hardware import Device, Profile


@dataclass(frozen=True)
class ModelSpec:
    id: str
    label: str
    filename: str
    """Nome con cui audio-separator carica il modello."""
    files: tuple[str, ...]
    """File che devono esistere nella cartella dei modelli perché sia installato."""
    size_mb: int
    license: str
    commercial_use: bool
    profiles: tuple[Profile, ...]
    description: str
    quality_rank: int
    """Più alto = qualità migliore. Ordina la scelta automatica."""
    stems: int
    devices: tuple[Device, ...]
    """Dispositivi su cui il modello può girare."""
    min_vram_mb: int
    """VRAM minima per l'esecuzione su GPU (stima prudente, vedi DECISIONI)."""
    min_ram_gb: float | None
    """RAM minima per l'esecuzione su CPU; ``None`` = nessun limite."""
    auto_on_cpu: bool
    """Se la scelta automatica può usarlo su CPU (False = troppo lento, solo manuale)."""
    tradeoffs: str
    """Compromessi spiegati nel selettore manuale."""


MODELS: dict[str, ModelSpec] = {
    "htdemucs_6s": ModelSpec(
        id="htdemucs_6s",
        label="HT-Demucs 6 stem",
        filename="htdemucs_6s.yaml",
        files=("htdemucs_6s.yaml", "5c90dfd2-34c22ccb.th"),
        size_mb=53,
        license="MIT",
        commercial_use=True,
        profiles=(Profile.LIGHT,),
        description="Leggero, adatto alla CPU. Chitarra e piano meno precisi.",
        quality_rank=10,
        stems=6,
        devices=(Device.CPU, Device.CUDA),
        min_vram_mb=2 * 1024,
        min_ram_gb=None,
        auto_on_cpu=True,
        tradeoffs=(
            "Veloce e leggero (circa la durata del brano su CPU). Voce, batteria e basso "
            "buoni; chitarra e soprattutto pianoforte spesso si mescolano con «altro»."
        ),
    ),
    "bs_roformer_sw": ModelSpec(
        id="bs_roformer_sw",
        label="BS-RoFormer SW",
        filename="BS-Roformer-SW.ckpt",
        files=("BS-Roformer-SW.ckpt", "BS-Roformer-SW.yaml"),
        size_mb=668,
        license="CC-BY-NC-SA-4.0",
        commercial_use=False,
        profiles=(Profile.BALANCED, Profile.MAX),
        description="Qualità massima, pensato per GPU NVIDIA. Solo uso non commerciale.",
        quality_rank=20,
        stems=6,
        devices=(Device.CUDA, Device.CPU),
        min_vram_mb=8 * 1024,
        min_ram_gb=8.0,
        auto_on_cpu=False,
        tradeoffs=(
            "Separazione più pulita, anche su chitarra e pianoforte. Su GPU NVIDIA richiede "
            "almeno 8 GB di VRAM; su CPU funziona ma è circa 6 volte più lento della durata "
            "del brano. Licenza non commerciale."
        ),
    ),
}

DOWNLOAD_CHECKS = "download_checks.json"
"""Elenco dei modelli che audio-separator legge a ogni caricamento: senza, va in rete."""

# Secondi di calcolo per secondo di audio, usati finché non ci sono misure reali.
DEFAULT_RATIOS: dict[tuple[str, Device], float] = {
    ("htdemucs_6s", Device.CPU): 1.0,
    ("htdemucs_6s", Device.CUDA): 0.05,
    ("bs_roformer_sw", Device.CPU): 6.0,
    ("bs_roformer_sw", Device.CUDA): 0.15,
}


def by_quality() -> list[ModelSpec]:
    return sorted(MODELS.values(), key=lambda m: -m.quality_rank)


def models_dir(data_dir: Path) -> Path:
    return data_dir / "models" / "separation"


def is_installed(spec: ModelSpec, data_dir: Path) -> bool:
    directory = models_dir(data_dir)
    files = (*spec.files, DOWNLOAD_CHECKS)
    return all((directory / f).is_file() for f in files)


def installed_ids(data_dir: Path) -> set[str]:
    return {m.id for m in MODELS.values() if is_installed(m, data_dir)}


def size_on_disk(spec: ModelSpec, data_dir: Path) -> int:
    directory = models_dir(data_dir)
    return sum((directory / f).stat().st_size for f in spec.files if (directory / f).is_file())


def model_for_profile(profile: Profile) -> ModelSpec:
    """Compatibilità: modello storico di ogni profilo."""
    return MODELS["bs_roformer_sw" if profile is not Profile.LIGHT else "htdemucs_6s"]


# ------------------------------------------------------------- integrità


def published_checksums() -> dict[str, str]:
    """SHA-256 pubblicati da audio-separator (``model-checksums.json``), senza importarlo."""
    spec = importlib.util.find_spec("audio_separator")
    if spec is None or spec.origin is None:
        return {}
    path = Path(spec.origin).parent / "model-checksums.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    sums = data.get("sha256", {}) if isinstance(data, dict) else {}
    return {str(k): str(v) for k, v in sums.items()} if isinstance(sums, dict) else {}


_verified: set[tuple[str, int, int]] = set()
_verified_lock = threading.Lock()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def corrupted_files(
    spec: ModelSpec, data_dir: Path, checksums: dict[str, str] | None = None
) -> list[str]:
    """File del modello presenti ma con SHA-256 diverso da quello pubblicato.

    I file senza checksum pubblicato non vengono segnalati. Il risultato positivo è in
    cache per percorso, dimensione e data di modifica: i pesi si leggono una sola volta.
    """
    sums = published_checksums() if checksums is None else checksums
    directory = models_dir(data_dir)
    bad: list[str] = []
    for name in spec.files:
        path = directory / name
        expected = sums.get(name)
        if expected is None or not path.is_file():
            continue
        stat = path.stat()
        key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
        with _verified_lock:
            if key in _verified:
                continue
        if sha256_of(path) != expected.lower():
            bad.append(name)
            continue
        with _verified_lock:
            _verified.add(key)
    return bad
