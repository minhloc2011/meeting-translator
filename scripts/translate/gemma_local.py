import time
from dataclasses import dataclass

from .prompt import Context, build_messages


@dataclass
class GemmaResult:
    text: str
    elapsed_ms: int


class GemmaLocal:
    def __init__(
        self,
        model_path: str,
        n_ctx: int = 4096,
        n_threads: int | None = None,
        *,
        llm=None,
    ):
        if llm is not None:
            self.llm = llm
            return

        from llama_cpp import Llama

        self.llm = Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_threads=n_threads,
            chat_format="gemma",
        )

    def translate(self, text: str, ctx: Context) -> GemmaResult:
        started = time.perf_counter()
        output = self.llm.create_chat_completion(
            messages=build_messages(text, ctx),
            temperature=0.0,
            top_p=0.9,
            max_tokens=192,
            stop=["\nJA:", "JA:", "\n\n", "Here are", "**Note", "Breakdown", "## "],
        )
        content = output["choices"][0]["message"]["content"].strip()
        return GemmaResult(
            text=content,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )
