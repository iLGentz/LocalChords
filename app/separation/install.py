"""Installazione dei modelli di separazione (usata da ``setup.ps1 -Models``).

    python -m app.separation.install --models auto     # 6 stem leggero + migliore per la GPU
    python -m app.separation.install --models all      # tutto il catalogo (~755 MB)
    python -m app.separation.install --models htdemucs_6s bs_roformer_sw
    python -m app.separation.install --verify          # solo controllo SHA-256

Il download usa audio-separator, che verifica ogni file con lo SHA-256 pubblicato in
``model-checksums.json`` e scrive su un file ``.partial`` prima di rinominarlo. Dopo il
download il controllo viene ripetuto qui. Exit code 0 = tutto installato e integro.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

from app.config import get_settings
from app.hardware import _probe_in_process, detect_gpus
from app.separation.models import (
    MODELS,
    ModelSpec,
    by_quality,
    corrupted_files,
    is_installed,
    models_dir,
)


def auto_selection(cuda_ready: bool, vram_mb: int) -> list[ModelSpec]:
    """Modelli utili su questo PC: sempre quello per la CPU, più quelli che la GPU regge."""
    out: list[ModelSpec] = []
    for spec in by_quality():
        on_cpu = spec.auto_on_cpu
        on_gpu = cuda_ready and vram_mb >= spec.min_vram_mb
        if on_cpu or on_gpu:
            out.append(spec)
    return out


def _resolve(names: Sequence[str]) -> list[ModelSpec]:
    if list(names) == ["none"]:
        return []
    if list(names) == ["all"]:
        return by_quality()
    if list(names) == ["auto"]:
        gpus = detect_gpus()
        vram = max((g.vram_mb or 0 for g in gpus), default=0)
        cuda = bool(_probe_in_process().get("torch_cuda"))
        chosen = auto_selection(cuda, vram)
        gpu_text = f"{gpus[0].name}, {vram // 1024} GB" if gpus else "nessuna GPU NVIDIA"
        print(f"Selezione automatica ({gpu_text}, CUDA {'sì' if cuda else 'no'}):")
        return chosen
    unknown = [n for n in names if n not in MODELS]
    if unknown:
        raise SystemExit(f"Modelli sconosciuti: {', '.join(unknown)} (validi: {', '.join(MODELS)})")
    return [MODELS[n] for n in names]


def _download(spec: ModelSpec) -> None:
    import logging

    from audio_separator.separator import Separator

    settings = get_settings()
    ffmpeg = settings.resolve_ffmpeg()
    if ffmpeg is not None:  # audio-separator cerca ffmpeg nel PATH già alla creazione
        os.environ["PATH"] = os.pathsep.join([str(ffmpeg.parent), os.environ.get("PATH", "")])
    directory = models_dir(settings.data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    sep = Separator(log_level=logging.WARNING, model_file_dir=str(directory))
    sep.download_model_files(spec.filename)


def install(specs: Sequence[ModelSpec], *, verify_only: bool = False) -> int:
    data_dir = get_settings().data_dir
    directory = models_dir(data_dir)
    failures = 0
    for spec in specs:
        licence = "" if spec.commercial_use else " — licenza NON commerciale"
        print(f"- {spec.label} (~{spec.size_mb} MB, {spec.license}{licence})")
        if is_installed(spec, data_dir):
            bad = corrupted_files(spec, data_dir)
            if not bad:
                print("    già installato, SHA-256 verificato")
                continue
            print(f"    file danneggiati: {', '.join(bad)}")
            if verify_only:
                failures += 1
                continue
            for name in bad:
                (directory / name).unlink(missing_ok=True)
        elif verify_only:
            print("    non installato")
            continue
        try:
            _download(spec)
        except Exception as exc:  # rete, checksum, disco: l'errore va mostrato, non nascosto
            print(f"    download non riuscito: {exc}", file=sys.stderr)
            failures += 1
            continue
        if not is_installed(spec, data_dir) or corrupted_files(spec, data_dir):
            print("    installazione incompleta o file non integri", file=sys.stderr)
            failures += 1
            continue
        print("    installato, SHA-256 verificato")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.separation.install")
    parser.add_argument(
        "--models",
        nargs="+",
        default=["auto"],
        help="auto | all | none | id dei modelli (" + ", ".join(MODELS) + ")",
    )
    parser.add_argument("--verify", action="store_true", help="solo verifica, nessun download")
    ns = parser.parse_args(argv)
    specs = by_quality() if ns.verify and ns.models == ["auto"] else _resolve(ns.models)
    if not specs:
        print("Nessun modello di separazione da installare.")
        return 0
    return install(specs, verify_only=ns.verify)


if __name__ == "__main__":
    sys.exit(main())
