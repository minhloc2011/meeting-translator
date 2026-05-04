"""Endpoint detection without a dedicated VAD."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

import numpy as np


SAMPLE_RATE = 16_000
SILENCE_DELTA_DB = 4.0
LOUD_DELTA_DB = 8.0
STRONG_ONSET_DELTA_DB = 12.0
SOFT_ONSET_DELTA_DB = 6.0
NOISE_FLOOR_UPDATE_AFTER_MS = 1500
NOISE_FLOOR_LERP = 0.2


def rms_dbfs(pcm_s16le: bytes) -> float:
    if not pcm_s16le:
        return -120.0
    samples = np.frombuffer(pcm_s16le, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    if rms <= 1e-7:
        return -120.0
    return 20.0 * math.log10(rms)


@dataclass
class EndpointState:
    smoothed_rms_db: float = -120.0
    noise_floor_db: float = -60.0
    noise_floor_frozen: bool = False
    silence_accum_ms: int = 0
    last_non_silent_at_ms: int = 0
    rms_history: deque[float] = field(default_factory=lambda: deque(maxlen=4))


class EndpointDecision(Enum):
    IDLE = "idle"
    OPEN = "open"
    KEEP = "keep"
    FINALIZE = "finalize"


def _is_silent(state: EndpointState, db: float) -> bool:
    return db < state.noise_floor_db + SILENCE_DELTA_DB


def update_acoustic(state: EndpointState, pcm: bytes, *, batch_ms: int) -> None:
    db = rms_dbfs(pcm)
    state.rms_history.append(db)
    state.smoothed_rms_db = sum(state.rms_history) / len(state.rms_history)

    if _is_silent(state, db):
        state.silence_accum_ms += batch_ms
    else:
        state.silence_accum_ms = 0
        state.last_non_silent_at_ms += batch_ms

    if (
        not state.noise_floor_frozen
        and state.silence_accum_ms >= NOISE_FLOOR_UPDATE_AFTER_MS
    ):
        state.noise_floor_db = (
            (1 - NOISE_FLOOR_LERP) * state.noise_floor_db
            + NOISE_FLOOR_LERP * state.smoothed_rms_db
        )


def decide_endpoint(
    state: EndpointState,
    *,
    has_active_utterance: bool,
    asr_stable: bool,
    silence_finalize_ms: int = 1500,
    hard_silence_ms: int = 2200,
) -> EndpointDecision:
    delta = state.smoothed_rms_db - state.noise_floor_db
    is_loud = delta >= LOUD_DELTA_DB
    is_above_silence = delta >= SILENCE_DELTA_DB

    if not has_active_utterance:
        if is_loud and state.silence_accum_ms == 0:
            return EndpointDecision.OPEN
        return EndpointDecision.IDLE

    if state.silence_accum_ms >= hard_silence_ms:
        return EndpointDecision.FINALIZE
    if state.silence_accum_ms >= silence_finalize_ms and asr_stable:
        return EndpointDecision.FINALIZE
    if is_above_silence:
        return EndpointDecision.KEEP
    return EndpointDecision.KEEP


class PrefillRing:
    """Bounded byte ring buffer for last N ms of PCM s16le mono."""

    def __init__(self, *, capacity_ms: int, sample_rate: int = SAMPLE_RATE):
        self.capacity_bytes = int(sample_rate * capacity_ms / 1000) * 2
        self._buf = bytearray()

    def push(self, pcm: bytes) -> None:
        self._buf.extend(pcm)
        if len(self._buf) > self.capacity_bytes:
            del self._buf[: len(self._buf) - self.capacity_bytes]

    def drain(self) -> bytes:
        out = bytes(self._buf)
        self._buf.clear()
        return out
