import time
from dataclasses import dataclass
from typing import Callable

from .gateway import GatewayClient, GatewayError
from .gemma_local import GemmaLocal
from .prompt import Context


@dataclass
class TranslationResult:
    text: str
    engine: str
    elapsed_ms: int


@dataclass
class Breaker:
    fail_threshold: int = 3
    cooldown_s: float = 30.0
    consecutive_failures: int = 0
    open_until: float = 0.0

    def is_open(self, now: float) -> bool:
        return now < self.open_until

    def record_fail(self, now: float) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.fail_threshold:
            self.open_until = now + self.cooldown_s
            self.consecutive_failures = 0

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.open_until = 0.0


class TranslationRouter:
    def __init__(
        self,
        profile: str,
        ctx: Context,
        gateway: GatewayClient | None,
        gemma: GemmaLocal | None,
        *,
        now: Callable[[], float] = time.monotonic,
    ):
        self.profile = profile
        self.ctx = ctx
        self.gateway = gateway
        self.gemma = gemma
        self.breaker = Breaker()
        self._now = now
        self.recent: list[dict] = []

    @classmethod
    def from_settings(cls, settings: dict) -> "TranslationRouter":
        profile = settings.get("translation", "llm_gateway_with_local_fallback")
        ctx = Context.from_settings(settings)
        gw_cfg = settings.get("gateway") or {}
        gateway = None
        if gw_cfg.get("base_url"):
            gateway = GatewayClient(
                gw_cfg.get("base_url", ""),
                gw_cfg.get("model", ""),
                gw_cfg.get("api_key_keychain_ref"),
                gw_cfg.get("timeout_ms", 5000),
            )

        gm_cfg = settings.get("gemma") or {}
        gemma = None
        if gm_cfg.get("model_path") and profile != "llm_gateway":
            try:
                gemma = GemmaLocal(
                    gm_cfg["model_path"],
                    n_ctx=gm_cfg.get("n_ctx", 4096),
                    n_threads=gm_cfg.get("n_threads"),
                )
            except Exception:
                if profile == "gemma3_local":
                    raise

        return cls(
            profile,
            ctx,
            gateway,
            gemma,
        )

    def translate(self, text: str) -> TranslationResult:
        ctx = Context(
            meeting_topic=self.ctx.meeting_topic,
            project_name=self.ctx.project_name,
            participants=self.ctx.participants,
            domain_terms=self.ctx.domain_terms,
            translation_terms=self.ctx.translation_terms,
            recent_segments=self.recent[-5:],
        )

        if self.profile == "gemma3_local":
            return self._local(text, ctx)
        if self.profile == "llm_gateway":
            return self._gateway(text, ctx, no_fallback=True)

        if self.breaker.is_open(self._now()):
            return self._local(text, ctx)

        return self._gateway(text, ctx, no_fallback=False)

    def _gateway(self, text: str, ctx: Context, *, no_fallback: bool) -> TranslationResult:
        if self.gateway is None:
            if no_fallback:
                return TranslationResult("[gateway unavailable]", "gateway-error", 0)
            return self._local(text, ctx)

        try:
            result = self.gateway.translate(text, ctx)
            self.breaker.record_success()
            self._remember(text, result.text)
            return TranslationResult(result.text, "gateway", result.elapsed_ms)
        except GatewayError as exc:
            self.breaker.record_fail(self._now())
            if no_fallback:
                return TranslationResult(f"[gateway error: {exc}]", "gateway-error", 0)
            return self._local(text, ctx)

    def _local(self, text: str, ctx: Context) -> TranslationResult:
        if self.gemma is None:
            return TranslationResult("[local engine unavailable]", "local-error", 0)

        result = self.gemma.translate(text, ctx)
        self._remember(text, result.text)
        return TranslationResult(result.text, "local", result.elapsed_ms)

    def _remember(self, ja: str, vi: str) -> None:
        self.recent.append({"original": ja, "translation": vi})
