import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

from model_paths import GEMMA_MODEL_PATH, KOTOBA_MLX_MODEL_DIR, WHISPER_TURBO_MODEL_DIR
from translate.gateway import _resolve_api_key


def ok(message: str) -> dict[str, Any]:
    return {"ok": True, "message": message}


def fail(message: str) -> dict[str, Any]:
    return {"ok": False, "message": message}


def runtime_label() -> str:
    return f"{sys.executable} (Python {sys.version.split()[0]})"


def import_module(name: str) -> None:
    __import__(name)


def check_asr(engine: str = "kotoba_whisper") -> dict[str, Any]:
    if engine == "kotoba_whisper":
        engine_label = "Kotoba-Whisper"
        module_name = "mlx_whisper"
        required_paths = [KOTOBA_MLX_MODEL_DIR]
    elif engine == "whisper_large_v3_turbo":
        engine_label = "Whisper large-v3-turbo"
        module_name = "faster_whisper"
        required_paths = [WHISPER_TURBO_MODEL_DIR]
    else:
        return fail(f"unknown ASR engine: {engine}")

    missing = [
        str(path)
        for path in required_paths
        if not Path(path).expanduser().exists()
    ]
    if missing:
        return fail(f"missing ASR model paths for {engine_label}: " + ", ".join(missing))

    try:
        import_module(module_name)
    except ModuleNotFoundError as exc:
        missing_module = exc.name or module_name
        return fail(
            f"missing Python package '{missing_module}' for {engine_label} in "
            f"{runtime_label()}; install scripts/requirements.txt"
        )
    except Exception as exc:
        return fail(f"failed to import {module_name} for {engine_label}: {exc}")

    return ok(f"{engine_label} runtime ready")


def check_gateway() -> dict[str, Any]:
    base_url = os.environ.get("MT_GATEWAY_BASE_URL", "").rstrip("/")
    model = os.environ.get("MT_GATEWAY_CHAT_MODEL", "")
    keychain_ref = os.environ.get("MT_GATEWAY_API_KEY_KEYCHAIN_REF")
    api_key = _resolve_api_key(keychain_ref)

    if not base_url:
        return fail("missing MT_GATEWAY_BASE_URL")
    if not model:
        return fail("missing MT_GATEWAY_CHAT_MODEL")
    if not api_key:
        return fail("missing MT_GATEWAY_API_KEY or keychain secret")

    body = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            json=body,
            headers=headers,
            timeout=1.5,
        )
        if 200 <= response.status_code < 300:
            return ok("gateway chat completions reachable")
        return fail(f"gateway returned HTTP {response.status_code}")
    except Exception as exc:
        return fail(f"gateway check failed: {exc}")


def check_gemma() -> dict[str, Any]:
    path = Path(os.environ.get("MT_GEMMA_MODEL_PATH", str(GEMMA_MODEL_PATH))).expanduser()
    if not path.exists():
        return fail(f"missing Gemma model: {path}")
    if not path.is_file():
        return fail(f"Gemma path is not a file: {path}")
    return ok(f"Gemma model found: {path}")


def check(component: str, detail: str = "") -> dict[str, Any]:
    if component == "asr":
        return check_asr(detail or "kotoba_whisper")
    if component == "gateway":
        return check_gateway()
    if component == "gemma":
        return check_gemma()
    return fail(f"unknown component: {component}")


def main() -> None:
    component = sys.argv[1] if len(sys.argv) > 1 else ""
    detail = sys.argv[2] if len(sys.argv) > 2 else ""
    print(json.dumps(check(component, detail), ensure_ascii=False))


if __name__ == "__main__":
    main()
