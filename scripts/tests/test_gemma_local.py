from translate.gemma_local import GemmaLocal
from translate.prompt import Context


class FakeLlama:
    def __init__(self):
        self.messages = None
        self.kwargs = {}

    def create_chat_completion(self, messages, **kwargs):
        self.messages = messages
        self.kwargs = kwargs
        return {"choices": [{"message": {"content": " nội dung dịch "}}]}


def test_gemma_local_translates_with_chat_completion():
    fake = FakeLlama()
    gemma = GemmaLocal("unused.gguf", llm=fake)

    result = gemma.translate("こんにちは", Context(project_name="Kaizen"))

    assert result.text == "nội dung dịch"
    assert fake.messages[1]["content"].count("Project: Kaizen") == 1
    assert fake.kwargs.get("temperature") == 0.0
    assert fake.kwargs.get("max_tokens") == 192
