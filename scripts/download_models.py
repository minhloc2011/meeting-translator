#!/usr/bin/env python3
import argparse
import os
from pathlib import Path

from huggingface_hub import snapshot_download

from model_paths import GEMMA_MODEL_PATH, KOTOBA_MLX_MODEL_DIR, WHISPER_TURBO_MODEL_DIR, model_root


MODELS = {
    "kotoba": {
        "repo_id": "kaiinui/kotoba-whisper-v2.0-mlx",
        "local_dir": KOTOBA_MLX_MODEL_DIR,
        "allow_patterns": None,
    },
    "whisper": {
        "repo_id": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "local_dir": WHISPER_TURBO_MODEL_DIR,
        "allow_patterns": None,
    },
    "gemma": {
        "repo_id": [
            "google/gemma-3-4b-it-qat-q4_0-gguf",
            "gitogati/gemma-3-4b-it-Q4_K_M-GGUF",
            "lm-kit/gemma-3-4b-instruct-gguf",
        ],
        "local_dir": GEMMA_MODEL_PATH.parent,
        "allow_patterns": ["*Q4_K_M*.gguf", "*q4_k_m*.gguf", "*q4_0*.gguf", "*.json", "*.md", "*.txt"],
    },
}


def download_one(name: str) -> None:
    spec = MODELS[name]
    local_dir = Path(spec["local_dir"]).expanduser()
    local_dir.mkdir(parents=True, exist_ok=True)
    repo_ids = spec["repo_id"] if isinstance(spec["repo_id"], list) else [spec["repo_id"]]
    last_error: Exception | None = None

    for repo_id in repo_ids:
        print(f"[download] {name}: {repo_id} -> {local_dir}", flush=True)
        try:
            snapshot_download(
                repo_id=repo_id,
                local_dir=str(local_dir),
                allow_patterns=spec["allow_patterns"],
                token=os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN"),
            )
            last_error = None
            break
        except Exception as exc:
            last_error = exc
            print(f"[download] {name}: candidate failed: {exc}", flush=True)

    if last_error is not None:
        raise last_error

    if name == "gemma":
        ggufs = sorted(local_dir.glob("*.gguf"))
        if not ggufs:
            raise RuntimeError(f"no GGUF file found in {local_dir}")
        target = Path(GEMMA_MODEL_PATH).expanduser()
        if target.exists() or target.is_symlink():
            target.unlink()
        target.symlink_to(ggufs[0].name)
        print(f"[download] gemma default symlink: {target} -> {ggufs[0].name}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Meeting Translator local models.")
    parser.add_argument(
        "models",
        nargs="*",
        choices=sorted(MODELS),
        default=sorted(MODELS),
        help="Models to download. Defaults to all.",
    )
    args = parser.parse_args()

    root = model_root()
    print(f"[download] model root: {root}", flush=True)

    failures: list[tuple[str, str]] = []
    for name in args.models:
        try:
            download_one(name)
        except Exception as exc:
            failures.append((name, str(exc)))
            print(f"[download] {name}: FAILED: {exc}", flush=True)

    if failures:
        failed = ", ".join(name for name, _ in failures)
        raise SystemExit(f"failed to download: {failed}")

    print("[download] complete", flush=True)


if __name__ == "__main__":
    main()
