from pathlib import Path


MODEL_ROOT = Path.home() / "Models" / "meeting-translator"
KOTOBA_MLX_MODEL_DIR = MODEL_ROOT / "kotoba-whisper-v2.0-mlx"
WHISPER_TURBO_MODEL_DIR = MODEL_ROOT / "whisper-large-v3-turbo"
GEMMA_MODEL_PATH = MODEL_ROOT / "gemma" / "gemma-3-local.gguf"


def model_root() -> Path:
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    return MODEL_ROOT


def default_model_paths() -> dict[str, str]:
    return {
        "model_root": str(MODEL_ROOT),
        "kotoba_mlx_model_dir": str(KOTOBA_MLX_MODEL_DIR),
        "whisper_turbo_model_dir": str(WHISPER_TURBO_MODEL_DIR),
        "gemma_model_path": str(GEMMA_MODEL_PATH),
    }
