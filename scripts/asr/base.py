from dataclasses import dataclass
from typing import Iterator, Protocol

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
    """Accumulate audio until there is enough context for ASR inference."""

    def __init__(self, window_ms: int = 1500, sample_rate: int = 16_000):
        self.window = int(sample_rate * window_ms / 1000)
        self.buf = np.zeros(0, dtype=np.float32)

    def push(self, pcm: bytes) -> np.ndarray | None:
        self.buf = np.concatenate([self.buf, pcm_bytes_to_float32(pcm)])
        if len(self.buf) >= self.window:
            out = self.buf[: self.window]
            self.buf = self.buf[self.window // 2 :]
            return out
        return None
