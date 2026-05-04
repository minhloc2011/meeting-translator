import sys
import types

from asr import asr_health, build_asr
from asr.kotoba_whisper import KotobaWhisperAsr
from asr.whisper_turbo import WhisperTurboAsr


class FakeWhisperModel:
    def __init__(self, model_path, device="auto", compute_type="auto"):
        self.model_path = model_path
        self.device = device
        self.compute_type = compute_type


def test_build_asr_selects_whisper_turbo(monkeypatch, tmp_path):
    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        types.SimpleNamespace(WhisperModel=FakeWhisperModel),
    )
    model_dir = tmp_path / "whisper"

    asr = build_asr(
        {
            "asr_engine": "whisper_large_v3_turbo",
            "model_paths": {"whisper_turbo_model_dir": str(model_dir)},
        }
    )

    assert isinstance(asr, WhisperTurboAsr)
    assert asr.model.model_path == str(model_dir)


def test_build_asr_selects_kotoba_on_macos(monkeypatch, tmp_path):
    monkeypatch.setitem(
        sys.modules,
        "mlx_whisper",
        types.SimpleNamespace(transcribe=lambda *_args, **_kwargs: {"text": ""}),
    )
    model_dir = tmp_path / "kotoba"

    asr = build_asr(
        {
            "asr_engine": "kotoba_whisper",
            "model_paths": {"kotoba_mlx_model_dir": str(model_dir)},
        }
    )

    assert isinstance(asr, KotobaWhisperAsr)
    assert asr.model_path == str(model_dir)


def test_asr_health_reports_unknown_engine():
    result = asr_health({"asr_engine": "unknown"})

    assert result["ok"] is False
    assert "unknown ASR engine" in result["message"]


def test_kotoba_uses_window_and_stride_from_settings(monkeypatch):
    captured = {}

    def fake_init(self, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("asr.kotoba_whisper.KotobaWhisperAsr.__init__", fake_init)
    settings = {
        "asr": {
            "window_ms": 5000,
            "stride_ms": 1500,
        }
    }

    KotobaWhisperAsr.from_settings(settings)
    assert captured["window_ms"] == 5000
    assert captured["stride_ms"] == 1500


def test_whisper_turbo_uses_window_and_stride_from_settings(monkeypatch):
    captured = {}

    def fake_init(self, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("asr.whisper_turbo.WhisperTurboAsr.__init__", fake_init)
    settings = {
        "asr": {
            "window_ms": 4000,
            "stride_ms": 1200,
        }
    }

    WhisperTurboAsr.from_settings(settings)
    assert captured["window_ms"] == 4000
    assert captured["stride_ms"] == 1200
