import wave
from pathlib import Path

import pytest


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "jp_short.wav"


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16_000
        return wav.readframes(wav.getnframes())


@pytest.mark.slow
def test_whisper_turbo_fixture_returns_text():
    pytest.importorskip("faster_whisper")
    if not FIXTURE.exists():
        pytest.skip("jp_short.wav fixture is not available")

    from asr.whisper_turbo import WhisperTurboAsr

    asr = WhisperTurboAsr()
    segments = list(asr.consume(read_pcm(FIXTURE)))

    assert segments
    assert any(segment.text.strip() for segment in segments)


@pytest.mark.slow
def test_kotoba_fixture_returns_text():
    pytest.importorskip("mlx_whisper")
    if not FIXTURE.exists():
        pytest.skip("jp_short.wav fixture is not available")

    from asr.kotoba_whisper import KotobaWhisperAsr

    asr = KotobaWhisperAsr()
    segments = list(asr.consume(read_pcm(FIXTURE)))

    assert segments
    assert any(segment.text.strip() for segment in segments)
