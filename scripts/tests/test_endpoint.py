import math

import numpy as np

from asr.endpoint import (
    EndpointDecision,
    EndpointState,
    PrefillRing,
    decide_endpoint,
    rms_dbfs,
    update_acoustic,
)


def _silence_pcm(ms: int = 200) -> bytes:
    samples = int(16_000 * ms / 1000)
    return (b"\x00\x00") * samples


def _tone_pcm(ms: int = 200, amplitude: float = 0.5) -> bytes:
    samples = int(16_000 * ms / 1000)
    t = np.arange(samples) / 16_000
    wave = (amplitude * np.sin(2 * math.pi * 440 * t) * 32767).astype("<i2")
    return wave.tobytes()


def test_rms_dbfs_silence_is_very_low():
    pcm = _silence_pcm(200)
    assert rms_dbfs(pcm) < -80.0


def test_rms_dbfs_loud_tone_is_high():
    pcm = _tone_pcm(200, amplitude=0.5)
    db = rms_dbfs(pcm)
    assert -10.0 < db < -5.0


def test_endpoint_state_defaults():
    state = EndpointState()
    assert state.smoothed_rms_db == -120.0
    assert state.noise_floor_db == -60.0
    assert state.silence_accum_ms == 0
    assert state.noise_floor_frozen is False


def test_smoothed_rms_is_average_of_history():
    state = EndpointState()
    update_acoustic(state, _silence_pcm(200), batch_ms=200)
    update_acoustic(state, _tone_pcm(200, 0.5), batch_ms=200)
    assert -120.0 < state.smoothed_rms_db < -5.0


def test_noise_floor_updates_only_after_silence_accum_above_1500ms():
    state = EndpointState()
    state.noise_floor_db = -50.0
    for _ in range(7):
        update_acoustic(state, _silence_pcm(200), batch_ms=200)
    assert state.noise_floor_db == -50.0

    update_acoustic(state, _silence_pcm(200), batch_ms=200)
    assert state.noise_floor_db < -55.0

    for _ in range(20):
        update_acoustic(state, _silence_pcm(200), batch_ms=200)
    assert state.noise_floor_db < -90.0


def test_noise_floor_frozen_does_not_update():
    state = EndpointState()
    state.noise_floor_frozen = True
    state.noise_floor_db = -50.0
    for _ in range(10):
        update_acoustic(state, _silence_pcm(200), batch_ms=200)
    assert state.noise_floor_db == -50.0


def test_silence_accum_resets_when_loud():
    state = EndpointState()
    update_acoustic(state, _silence_pcm(200), batch_ms=200)
    update_acoustic(state, _silence_pcm(200), batch_ms=200)
    update_acoustic(state, _tone_pcm(200, 0.5), batch_ms=200)
    assert state.silence_accum_ms == 0


def test_decide_open_when_strong_onset_above_threshold():
    state = EndpointState()
    state.noise_floor_db = -60.0
    state.smoothed_rms_db = -45.0
    decision = decide_endpoint(state, has_active_utterance=False, asr_stable=False)
    assert decision == EndpointDecision.OPEN


def test_decide_keep_when_above_silence_threshold_during_active():
    state = EndpointState()
    state.noise_floor_db = -60.0
    state.smoothed_rms_db = -55.0
    state.silence_accum_ms = 200
    decision = decide_endpoint(state, has_active_utterance=True, asr_stable=False)
    assert decision == EndpointDecision.KEEP


def test_decide_finalize_when_long_silence_and_asr_stable():
    state = EndpointState()
    state.noise_floor_db = -60.0
    state.smoothed_rms_db = -65.0
    state.silence_accum_ms = 1500
    decision = decide_endpoint(
        state,
        has_active_utterance=True,
        asr_stable=True,
        silence_finalize_ms=1500,
    )
    assert decision == EndpointDecision.FINALIZE


def test_decide_finalize_on_hard_silence_even_if_unstable():
    state = EndpointState()
    state.noise_floor_db = -60.0
    state.smoothed_rms_db = -65.0
    state.silence_accum_ms = 2500
    decision = decide_endpoint(
        state,
        has_active_utterance=True,
        asr_stable=False,
        silence_finalize_ms=1500,
        hard_silence_ms=2200,
    )
    assert decision == EndpointDecision.FINALIZE


def test_prefill_ring_keeps_last_n_ms():
    ring = PrefillRing(capacity_ms=600, sample_rate=16_000)
    for _ in range(5):
        ring.push(_silence_pcm(200))
    out = ring.drain()
    assert len(out) == int(16_000 * 0.6) * 2


def test_prefill_ring_drain_clears_buffer():
    ring = PrefillRing(capacity_ms=600, sample_rate=16_000)
    ring.push(_silence_pcm(200))
    ring.drain()
    assert len(ring.drain()) == 0
