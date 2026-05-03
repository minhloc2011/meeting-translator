from typing import Any

from .kotoba_whisper import KotobaWhisperAsr
from .whisper_turbo import WhisperTurboAsr


def _asr_engine(settings: dict[str, Any]) -> str:
    value = settings.get("asr_engine", "kotoba_whisper")
    if isinstance(value, str):
        return value
    return "kotoba_whisper"


def build_asr(settings: dict[str, Any]):
    engine = _asr_engine(settings)
    if engine == "whisper_large_v3_turbo":
        return WhisperTurboAsr.from_settings(settings)
    if engine == "kotoba_whisper":
        return KotobaWhisperAsr.from_settings(settings)
    raise ValueError(f"unknown ASR engine: {engine}")


def asr_health(settings: dict[str, Any]) -> dict[str, Any]:
    try:
        build_asr(settings)
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
