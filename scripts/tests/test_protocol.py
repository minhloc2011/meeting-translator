import json
import subprocess
import sys
from pathlib import Path


def test_configure_then_shutdown_emits_ready_and_status():
    script = Path(__file__).resolve().parents[1] / "local_pipeline.py"
    process = subprocess.Popen(
        [sys.executable, str(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    assert process.stdin is not None
    assert process.stdout is not None

    process.stdin.write(json.dumps({"type": "configure", "settings": {}}) + "\n")
    process.stdin.write(json.dumps({"type": "shutdown"}) + "\n")
    process.stdin.flush()

    stdout, stderr = process.communicate(timeout=5)
    assert process.returncode == 0, stderr

    events = [json.loads(line) for line in stdout.splitlines()]
    assert any(event["type"] == "ready" for event in events)
    assert any(
        event["type"] == "status" and event["message"] == "ready"
        for event in events
    )


def test_pipeline_emits_new_protocol_when_audio_triggers_decode():
    from local_pipeline import emit_utterance_events

    captured = []
    emit_utterance_events(
        [
            {
                "type": "utterance_started",
                "utterance_id": "u_1",
                "started_at_ms": 0,
            }
        ],
        emit=captured.append,
    )
    assert captured[0]["type"] == "utterance_started"
    assert captured[0]["utterance_id"] == "u_1"
