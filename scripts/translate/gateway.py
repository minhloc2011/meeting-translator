import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .prompt import Context, build_messages


@dataclass
class GatewayResult:
    text: str
    elapsed_ms: int


class GatewayError(Exception):
    pass


def _resolve_api_key(keychain_ref: str | None) -> str | None:
    if keychain_ref:
        try:
            import keyring

            value = keyring.get_password("meeting-translator", keychain_ref)
            if value:
                return value
        except Exception:
            pass

    return os.environ.get("MT_GATEWAY_API_KEY") or None


class GatewayClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key_keychain_ref: str | None,
        timeout_ms: int,
        *,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        api_key: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout_ms / 1000
        self.api_key = api_key if api_key is not None else _resolve_api_key(api_key_keychain_ref)
        self._client = client or httpx.Client(transport=transport)

    def translate(self, text: str, ctx: Context) -> GatewayResult:
        if not self.api_key:
            raise GatewayError("missing MT_GATEWAY_API_KEY (.env or keychain)")
        if not self.base_url:
            raise GatewayError("missing gateway base_url")
        if not self.model:
            raise GatewayError("missing gateway model")

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        body: dict[str, Any] = {
            "model": self.model,
            "messages": build_messages(text, ctx),
            "temperature": 0.2,
            "max_tokens": 512,
        }

        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=body,
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"].strip()
            if not content:
                raise GatewayError("empty response")
            return GatewayResult(
                text=content,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            )
        except GatewayError:
            raise
        except (httpx.TimeoutException, httpx.HTTPError, KeyError, ValueError) as exc:
            raise GatewayError(str(exc)) from exc
