from asr.base import FrameBuffer, pcm_bytes_to_float32


def test_pcm_bytes_to_float32_converts_s16le():
    out = pcm_bytes_to_float32(b"\x00\x00\xff\x7f\x00\x80")

    assert out[0] == 0.0
    assert 0.9999 < out[1] < 1.0
    assert out[2] == -1.0


def test_emits_when_window_filled():
    fb = FrameBuffer(window_ms=200)
    half = b"\x00\x00" * 1600

    assert fb.push(half) is None

    out = fb.push(half)
    assert out is not None
    assert len(out) == 3200


def test_keeps_half_window_overlap_after_emit():
    fb = FrameBuffer(window_ms=200)
    full = b"\x00\x00" * 3200

    assert fb.push(full) is not None
    assert len(fb.buf) == 1600


def test_ring_mode_emits_window_every_stride():
    fb = FrameBuffer(window_ms=600, stride_ms=200, mode="ring")
    chunk = b"\x00\x00" * 3200

    assert fb.push(chunk) is None
    assert fb.push(chunk) is None

    out = fb.push(chunk)
    assert out is not None
    assert len(out) == 16_000 * 600 // 1000

    out2 = fb.push(chunk)
    assert out2 is not None
    assert len(out2) == 16_000 * 600 // 1000


def test_legacy_mode_still_works():
    fb = FrameBuffer(window_ms=200)
    full = b"\x00\x00" * 3200
    assert fb.push(full) is not None
    assert len(fb.buf) == 1600
