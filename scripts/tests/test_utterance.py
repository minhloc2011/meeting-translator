import math

import numpy as np

from asr.utterance import ActiveUtterance, UtteranceManager, generate_utterance_id


def test_generate_utterance_id_is_unique():
    first = generate_utterance_id()
    second = generate_utterance_id()
    assert first != second
    assert first.startswith("u_")


def test_active_utterance_initial_state():
    utterance = ActiveUtterance(utterance_id="u_001", started_at_ms=1000)
    assert utterance.utterance_id == "u_001"
    assert utterance.started_at_ms == 1000
    assert utterance.revision == 0
    assert utterance.transcript_text == ""
    assert utterance.status == "drafting"


def _silence(ms=200):
    return b"\x00\x00" * (16_000 * ms // 1000)


def _tone(ms=200, amp=0.5):
    sample_count = 16_000 * ms // 1000
    t = np.arange(sample_count) / 16_000
    return (amp * np.sin(2 * math.pi * 440 * t) * 32767).astype("<i2").tobytes()


def test_observe_audio_does_not_open_on_silence():
    manager = UtteranceManager(now_ms=lambda: 0)
    events = manager.observe_audio(_silence(200), batch_ms=200)
    assert events == []
    assert manager.active is None


def test_observe_audio_opens_utterance_on_loud_onset():
    clock = [0]
    manager = UtteranceManager(now_ms=lambda: clock[0])
    for _ in range(15):
        manager.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200

    started_event = None
    for _ in range(4):
        events = manager.observe_audio(_tone(200, 0.8), batch_ms=200)
        for event in events:
            if event["type"] == "utterance_started":
                started_event = event
        clock[0] += 200

    assert started_event is not None
    assert manager.active is not None
    assert started_event["utterance_id"] == manager.active.utterance_id


def _prime_and_open(manager, clock):
    for _ in range(15):
        manager.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200
    for _ in range(4):
        manager.observe_audio(_tone(200, 0.8), batch_ms=200)
        clock[0] += 200


def test_observe_decode_emits_transcript_updated_with_revision():
    clock = [0]
    manager = UtteranceManager(now_ms=lambda: clock[0])
    _prime_and_open(manager, clock)
    assert manager.active is not None

    events = manager.observe_decode("リリース前にAPI仕様を", stride_ms=1500)
    assert events[0]["type"] == "transcript_updated"
    assert events[0]["utterance_id"] == manager.active.utterance_id
    assert events[0]["revision"] == 1
    assert events[0]["text"] == "リリース前にAPI仕様を"

    events = manager.observe_decode(
        "リリース前にAPI仕様をもう一度確認したいです",
        stride_ms=1500,
    )
    assert events[0]["revision"] == 2
    assert "もう一度確認したいです" in events[0]["text"]


def test_observe_decode_without_active_utterance_is_noop():
    manager = UtteranceManager(now_ms=lambda: 0)
    events = manager.observe_decode("anything", stride_ms=1500)
    assert events == []


def test_finalize_after_silence_finalize_ms():
    clock = [0]
    manager = UtteranceManager(
        now_ms=lambda: clock[0],
        silence_finalize_ms=1500,
    )
    _prime_and_open(manager, clock)
    assert manager.active is not None
    manager.observe_decode("こんにちは。", stride_ms=1500)
    manager.observe_decode("こんにちは。", stride_ms=1500)

    finalize_events = []
    for _ in range(8):
        finalize_events.extend(manager.observe_audio(_silence(200), batch_ms=200))
        clock[0] += 200
    types = [event["type"] for event in finalize_events]
    assert "utterance_finalized" in types
    assert manager.active is None


def test_finalize_resets_noise_floor_frozen():
    clock = [0]
    manager = UtteranceManager(now_ms=lambda: clock[0], silence_finalize_ms=400)
    _prime_and_open(manager, clock)
    manager.observe_decode("テスト", stride_ms=1500)
    manager.observe_decode("テスト", stride_ms=1500)
    for _ in range(4):
        manager.observe_audio(_silence(200), batch_ms=200)
        clock[0] += 200
    assert manager.active is None
    assert manager.endpoint.noise_floor_frozen is False
