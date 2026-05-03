import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from model_paths import KOTOBA_MLX_MODEL_DIR

from .base import AsrSegment, FrameBuffer


class KotobaWhisperAsr:
    def __init__(
        self,
        model_path: str | None = None,
        *,
        frame_buffer: FrameBuffer | None = None,
    ):
        self.fb = frame_buffer or FrameBuffer()
        self.model_path = str(Path(model_path or KOTOBA_MLX_MODEL_DIR).expanduser())

        if sys.platform != "darwin":
            raise RuntimeError("Kotoba MLX ASR is only supported on macOS in Phase 1")

        import mlx_whisper

        self._mlx = mlx_whisper

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> "KotobaWhisperAsr":
        model_paths = settings.get("model_paths") or {}
        asr_cfg = settings.get("asr") or {}
        return cls(
            model_path=asr_cfg.get("kotoba_mlx_model_path")
            or model_paths.get("kotoba_mlx_model_dir")
        )

    def consume(self, pcm: bytes) -> Iterator[AsrSegment]:
        window = self.fb.push(pcm)
        if window is None:
            return

        started = time.perf_counter()
        result = self._mlx.transcribe(
            window,
            path_or_hf_repo=self.model_path,
            language="ja",
        )
        text = (result.get("text") or "").strip()
        if text:
            yield AsrSegment(
                text=text,
                partial=False,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            )
