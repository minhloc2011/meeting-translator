import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from model_paths import WHISPER_TURBO_MODEL_DIR

from .base import AsrSegment, FrameBuffer


class WhisperTurboAsr:
    def __init__(
        self,
        model_path: str | None = None,
        *,
        device: str = "auto",
        compute_type: str = "auto",
        frame_buffer: FrameBuffer | None = None,
    ):
        from faster_whisper import WhisperModel

        self.model_path = str(Path(model_path or WHISPER_TURBO_MODEL_DIR).expanduser())
        self.model = WhisperModel(self.model_path, device=device, compute_type=compute_type)
        self.fb = frame_buffer or FrameBuffer()

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> "WhisperTurboAsr":
        model_paths = settings.get("model_paths") or {}
        asr_cfg = settings.get("asr") or {}
        return cls(
            model_path=asr_cfg.get("whisper_turbo_model_path")
            or model_paths.get("whisper_turbo_model_dir"),
            device=asr_cfg.get("device", "auto"),
            compute_type=asr_cfg.get("compute_type", "auto"),
        )

    def consume(self, pcm: bytes) -> Iterator[AsrSegment]:
        window = self.fb.push(pcm)
        if window is None:
            return

        started = time.perf_counter()
        segments, _info = self.model.transcribe(
            window,
            language="ja",
            vad_filter=True,
            beam_size=1,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        for segment in segments:
            text = segment.text.strip()
            if text:
                yield AsrSegment(text=text, partial=False, elapsed_ms=elapsed_ms)
