from dataclasses import dataclass
from typing import Iterator, Literal, Protocol

import numpy as np


@dataclass
class AsrSegment:
    text: str
    partial: bool
    elapsed_ms: int


class Asr(Protocol):
    def consume(self, pcm_s16le: bytes) -> Iterator[AsrSegment]:
        ...


def pcm_bytes_to_float32(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


class FrameBuffer:
    """Accumulate audio until there is enough context for ASR inference.

    Two modes:
      - "halfwindow" (legacy): emit when window_ms is full, drop first half.
      - "ring": emit the last window_ms of audio every stride_ms.
    """

    def __init__(
        self,
        window_ms: int = 1500,
        sample_rate: int = 16_000,
        *,
        stride_ms: int | None = None,
        mode: Literal["halfwindow", "ring"] = "halfwindow",
    ):
        self.window = int(sample_rate * window_ms / 1000)
        self.sample_rate = sample_rate
        self.mode = mode
        self.stride = int(sample_rate * (stride_ms or window_ms) / 1000)
        self.buf = np.zeros(0, dtype=np.float32)
        self._samples_since_last_emit = 0

    def push(self, pcm: bytes) -> np.ndarray | None:
        chunk = pcm_bytes_to_float32(pcm)
        self.buf = np.concatenate([self.buf, chunk])

        if self.mode == "halfwindow":
            if len(self.buf) >= self.window:
                out = self.buf[: self.window]
                self.buf = self.buf[self.window // 2 :]
                return out
            return None

        self._samples_since_last_emit += len(chunk)
        if len(self.buf) > self.window:
            self.buf = self.buf[-self.window :]
        if len(self.buf) >= self.window and self._samples_since_last_emit >= self.stride:
            self._samples_since_last_emit = 0
            return self.buf.copy()
        return None
