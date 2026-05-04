"""Utterance state machine primitives."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Callable, Literal, Optional

from .dedupe import (
    DedupeState,
    merge_overlap_decode,
    promote_stable_prefix,
)
from .endpoint import (
    EndpointDecision,
    EndpointState,
    PrefillRing,
    decide_endpoint,
    update_acoustic,
)


def generate_utterance_id() -> str:
    return "u_" + secrets.token_hex(6)


@dataclass
class ActiveUtterance:
    utterance_id: str
    started_at_ms: int
    revision: int = 0
    transcript_text: str = ""
    confirmed_prefix: str = ""
    status: Literal["drafting", "finalized"] = "drafting"
    dedupe: DedupeState = field(default_factory=DedupeState)


class UtteranceManager:
    def __init__(
        self,
        now_ms: Callable[[], int],
        *,
        prefill_capacity_ms: int = 600,
        silence_finalize_ms: int = 900,
        hard_silence_ms: int = 1600,
        max_utterance_ms: int = 12_000,
    ):
        self.now_ms = now_ms
        self.endpoint = EndpointState()
        self.prefill = PrefillRing(capacity_ms=prefill_capacity_ms)
        self.active: Optional[ActiveUtterance] = None
        self.silence_finalize_ms = silence_finalize_ms
        self.hard_silence_ms = hard_silence_ms
        self.max_utterance_ms = max_utterance_ms
        self.pending_audio_for_active = bytearray()

    def observe_audio(self, pcm: bytes, *, batch_ms: int) -> list[dict]:
        events: list[dict] = []
        update_acoustic(self.endpoint, pcm, batch_ms=batch_ms)
        self.prefill.push(pcm)

        asr_stable = self.active is not None and self.active.dedupe.stable_decode_count >= 1
        decision = decide_endpoint(
            self.endpoint,
            has_active_utterance=self.active is not None,
            asr_stable=asr_stable,
            silence_finalize_ms=self.silence_finalize_ms,
            hard_silence_ms=self.hard_silence_ms,
        )

        if decision == EndpointDecision.OPEN and self.active is None:
            self.endpoint.noise_floor_frozen = True
            backfill = self.prefill.drain()
            self.active = ActiveUtterance(
                utterance_id=generate_utterance_id(),
                started_at_ms=self.now_ms(),
            )
            self.pending_audio_for_active = bytearray(backfill)
            self.pending_audio_for_active.extend(pcm)
            events.append(
                {
                    "type": "utterance_started",
                    "utterance_id": self.active.utterance_id,
                    "started_at_ms": self.active.started_at_ms,
                }
            )
        elif self.active is not None:
            self.pending_audio_for_active.extend(pcm)
            elapsed = self.now_ms() - self.active.started_at_ms
            if decision == EndpointDecision.FINALIZE or elapsed >= self.max_utterance_ms:
                events.append(self._finalize_active())

        return events

    def observe_decode(self, raw_text: str, *, stride_ms: int) -> list[dict]:
        if self.active is None:
            return []

        result = merge_overlap_decode(
            self.active.dedupe,
            raw_text,
            stride_ms=stride_ms,
            acoustic_boundary=False,
        )
        promote_stable_prefix(self.active.dedupe, current_merged=result.merged_text)
        self.active.confirmed_prefix = self.active.dedupe.confirmed_prefix

        if result.merged_text == self.active.transcript_text:
            return []

        self.active.revision += 1
        self.active.transcript_text = result.merged_text
        return [
            {
                "type": "transcript_updated",
                "utterance_id": self.active.utterance_id,
                "revision": self.active.revision,
                "text": self.active.transcript_text,
                "confirmed_prefix": self.active.confirmed_prefix,
            }
        ]

    def _finalize_active(self) -> dict:
        assert self.active is not None
        finalized = self.active
        finalized.status = "finalized"
        event = {
            "type": "utterance_finalized",
            "utterance_id": finalized.utterance_id,
            "text": finalized.transcript_text,
            "revision": finalized.revision,
        }
        self.active = None
        self.endpoint.noise_floor_frozen = False
        self.endpoint.silence_accum_ms = 0
        self.pending_audio_for_active = bytearray()
        return event
