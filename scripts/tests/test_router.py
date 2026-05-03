from translate.gateway import GatewayError, GatewayResult
from translate.gemma_local import GemmaResult
from translate.prompt import Context
from translate.router import TranslationRouter
import translate.router as router_module


class FakeGateway:
    def __init__(self, behavior):
        self.behavior = list(behavior)
        self.contexts = []

    def translate(self, text, ctx):
        self.contexts.append(ctx)
        behavior = self.behavior.pop(0)
        if isinstance(behavior, Exception):
            raise behavior
        return GatewayResult(text=behavior, elapsed_ms=10)


class FakeGemma:
    def __init__(self):
        self.contexts = []

    def translate(self, text, ctx):
        self.contexts.append(ctx)
        return GemmaResult(text=f"[local]{text}", elapsed_ms=20)


def make_router(profile, gateway_behavior, *, now=lambda: 0.0):
    return TranslationRouter(
        profile,
        Context(),
        FakeGateway(gateway_behavior),
        FakeGemma(),
        now=now,
    )


def test_gateway_happy_path():
    router = make_router("llm_gateway_with_local_fallback", ["xin chào"])

    out = router.translate("こんにちは")

    assert out.engine == "gateway"
    assert out.text == "xin chào"


def test_falls_back_to_local_on_error():
    router = make_router("llm_gateway_with_local_fallback", [GatewayError("timeout")])

    out = router.translate("こんにちは")

    assert out.engine == "local"
    assert out.text == "[local]こんにちは"


def test_three_gateway_errors_open_breaker_for_30_seconds():
    now = [100.0]
    router = make_router(
        "llm_gateway_with_local_fallback",
        [GatewayError("1"), GatewayError("2"), GatewayError("3"), "gateway-ok"],
        now=lambda: now[0],
    )

    assert router.translate("a").engine == "local"
    assert router.translate("b").engine == "local"
    assert router.translate("c").engine == "local"
    assert router.breaker.is_open(129.9)

    out = router.translate("d")
    assert out.engine == "local"

    now[0] = 130.1
    out = router.translate("e")
    assert out.engine == "gateway"
    assert out.text == "gateway-ok"


def test_gemma3_local_profile_skips_gateway():
    router = make_router("gemma3_local", [GatewayError("should not be used")])

    out = router.translate("機密")

    assert out.engine == "local"
    assert out.text == "[local]機密"
    assert len(router.gateway.behavior) == 1


def test_llm_gateway_profile_returns_gateway_error_without_fallback():
    router = make_router("llm_gateway", [GatewayError("down")])

    out = router.translate("こんにちは")

    assert out.engine == "gateway-error"
    assert "down" in out.text


def test_recent_context_is_capped_at_five_for_gateway_prompt():
    router = make_router("llm_gateway_with_local_fallback", [f"vi{i}" for i in range(7)])

    for i in range(7):
        router.translate(f"ja{i}")

    last_ctx = router.gateway.contexts[-1]
    assert len(last_ctx.recent_segments) == 5
    assert last_ctx.recent_segments[0]["original"] == "ja1"
    assert last_ctx.recent_segments[-1]["original"] == "ja5"


def test_from_settings_keeps_gateway_when_gemma_init_fails(monkeypatch):
    class FakeGatewayClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def translate(self, text, _ctx):
            return GatewayResult(text=f"[gw]{text}", elapsed_ms=5)

    class BrokenGemma:
        def __init__(self, *_args, **_kwargs):
            raise ModuleNotFoundError(name="llama_cpp")

    monkeypatch.setattr(router_module, "GatewayClient", FakeGatewayClient)
    monkeypatch.setattr(router_module, "GemmaLocal", BrokenGemma)

    router = TranslationRouter.from_settings(
        {
            "translation": "llm_gateway_with_local_fallback",
            "gateway": {
                "base_url": "https://gateway.test/api/v1",
                "model": "gemma-test",
                "timeout_ms": 1000,
            },
            "gemma": {"model_path": "/tmp/gemma.gguf"},
        }
    )

    out = router.translate("こんにちは")

    assert out.engine == "gateway"
    assert out.text == "[gw]こんにちは"


def test_from_settings_raises_for_gemma_local_when_gemma_init_fails(monkeypatch):
    class BrokenGemma:
        def __init__(self, *_args, **_kwargs):
            raise ModuleNotFoundError(name="llama_cpp")

    monkeypatch.setattr(router_module, "GemmaLocal", BrokenGemma)

    try:
        TranslationRouter.from_settings(
            {
                "translation": "gemma3_local",
                "gemma": {"model_path": "/tmp/gemma.gguf"},
            }
        )
    except ModuleNotFoundError as exc:
        assert exc.name == "llama_cpp"
    else:
        raise AssertionError("expected ModuleNotFoundError")
