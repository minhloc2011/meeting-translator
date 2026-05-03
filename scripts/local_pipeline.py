import base64
import json
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv() -> bool:
        return False


load_dotenv()

from model_paths import default_model_paths


@dataclass
class Segment:
    text: str
    partial: bool = False
    elapsed_ms: int = 0


@dataclass
class Translation:
    text: str
    engine: str = "stub"
    elapsed_ms: int = 0


class UnavailableAsr:
    def __init__(self, reason: str):
        self.reason = reason

    def consume(self, _chunk: bytes) -> list[Segment]:
        raise RuntimeError(f"ASR unavailable: {self.reason}")


class UnavailableRouter:
    def __init__(self, reason: str):
        self.reason = reason

    @classmethod
    def from_settings(cls, _settings: dict[str, Any]) -> "UnavailableRouter":
        return cls("not configured")

    def translate(self, text: str) -> Translation:
        raise RuntimeError(f"translation router unavailable: {self.reason}")


def runtime_label() -> str:
    return f"{sys.executable} (Python {sys.version.split()[0]})"


def selected_asr_engine(settings: dict[str, Any]) -> str:
    value = settings.get("asr_engine", "kotoba_whisper")
    if isinstance(value, str):
        return value
    return "kotoba_whisper"


def format_dependency_error(
    component: str,
    exc: Exception,
    settings: Optional[dict[str, Any]] = None,
) -> str:
    if isinstance(exc, ModuleNotFoundError):
        missing = exc.name or str(exc)
        if component == "ASR":
            engine = selected_asr_engine(settings or {})
            return (
                f"ASR dependency missing for {engine}: {missing}. "
                f"Python runtime: {runtime_label()}. Install scripts/requirements.txt."
            )
        return (
            f"{component} dependency missing: {missing}. "
            f"Python runtime: {runtime_label()}. Install scripts/requirements.txt."
        )
    return str(exc)


def build_asr_from_settings(settings: dict[str, Any]) -> Any:
    try:
        from asr import build_asr

        return build_asr(settings)
    except Exception as exc:
        message = format_dependency_error("ASR", exc, settings)
        emit_error(f"asr init failed: {message}")
        return UnavailableAsr(message)


def build_router_from_settings(settings: dict[str, Any]) -> Any:
    try:
        from translate.router import TranslationRouter

        return TranslationRouter.from_settings(settings)
    except Exception as exc:
        message = format_dependency_error("translation router", exc, settings)
        emit_error(f"translation router init failed: {message}")
        return UnavailableRouter(message)


def with_model_defaults(settings: dict[str, Any]) -> dict[str, Any]:
    merged = dict(settings)
    model_defaults = default_model_paths()
    merged.setdefault("model_paths", model_defaults)

    gemma = dict(merged.get("gemma") or {})
    gemma.setdefault("model_path", model_defaults["gemma_model_path"])
    merged["gemma"] = gemma

    return merged


def emit(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def emit_error(message: str) -> None:
    emit({"type": "error", "message": message})


def main() -> None:
    asr: Optional[Any] = None
    router: Optional[Any] = None
    audio_q: "queue.Queue[Optional[bytes]]" = queue.Queue()
    worker_started = False

    emit({"type": "ready"})

    def asr_loop() -> None:
        nonlocal asr, router

        while True:
            chunk = audio_q.get()
            if chunk is None:
                return

            if asr is None or router is None:
                emit_error("sidecar is not configured")
                continue

            try:
                segments = asr.consume(chunk)
                for seg in segments:
                    emit(
                        {
                            "type": "partial" if seg.partial else "result",
                            "original": seg.text,
                            "language": "ja",
                            "speaker": None,
                            "timing": {"asr_ms": seg.elapsed_ms},
                        }
                    )
                    if not seg.partial:
                        vi = router.translate(seg.text)
                        emit(
                            {
                                "type": "translated",
                                "original": seg.text,
                                "translation": vi.text,
                                "engine": vi.engine,
                                "timing": {"translate_ms": vi.elapsed_ms},
                            }
                        )
            except Exception as exc:
                emit_error(str(exc))

    worker = threading.Thread(target=asr_loop, daemon=True)

    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            emit_error("invalid json")
            continue

        msg_type = msg.get("type")

        if msg_type == "configure":
            settings = msg.get("settings", {})
            if not isinstance(settings, dict):
                emit_error("configure.settings must be an object")
                continue

            settings = with_model_defaults(settings)
            asr = build_asr_from_settings(settings)
            router = build_router_from_settings(settings)
            if not worker_started:
                worker.start()
                worker_started = True
            emit({"type": "status", "message": "ready"})

        elif msg_type == "audio":
            try:
                audio_q.put(base64.b64decode(msg["pcm_b64"]))
            except Exception as exc:
                emit_error(f"invalid audio payload: {exc}")

        elif msg_type == "translate":
            if router is None:
                router = UnavailableRouter.from_settings({})
            try:
                vi = router.translate(str(msg.get("text", "")))
                emit(
                    {
                        "type": "translated",
                        "original": msg.get("text", ""),
                        "translation": vi.text,
                        "engine": vi.engine,
                        "timing": {"translate_ms": vi.elapsed_ms},
                    }
                )
            except Exception as exc:
                emit_error(str(exc))

        elif msg_type == "shutdown":
            audio_q.put(None)
            return

        else:
            emit_error(f"unknown message type: {msg_type}")


if __name__ == "__main__":
    main()
