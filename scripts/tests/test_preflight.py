from pathlib import Path

import preflight


def test_check_asr_reports_missing_selected_engine_module(monkeypatch, tmp_path):
    model_dir = tmp_path / "kotoba"
    model_dir.mkdir()

    monkeypatch.setattr(preflight, "KOTOBA_MLX_MODEL_DIR", Path(model_dir))
    monkeypatch.setattr(preflight, "runtime_label", lambda: "/tmp/python3 (Python 3.11.9)")

    def fail_import(name: str) -> None:
        raise ModuleNotFoundError(name=name)

    monkeypatch.setattr(preflight, "import_module", fail_import)

    result = preflight.check_asr("kotoba_whisper")

    assert result["ok"] is False
    assert "mlx_whisper" in result["message"]
    assert "install scripts/requirements.txt" in result["message"]


def test_check_asr_returns_unknown_engine_for_invalid_value():
    result = preflight.check_asr("unknown")

    assert result["ok"] is False
    assert "unknown ASR engine" in result["message"]
