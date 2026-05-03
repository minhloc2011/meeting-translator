from translate.gemma_local import GemmaLocal
from translate.prompt import Context


class FakeLlama:
    def __init__(self):
        self.messages = None

    def create_chat_completion(self, messages, temperature, max_tokens):
        self.messages = messages
        assert temperature == 0.2
        assert max_tokens == 512
        return {"choices": [{"message": {"content": " nội dung dịch "}}]}


def test_gemma_local_translates_with_chat_completion():
    fake = FakeLlama()
    gemma = GemmaLocal("unused.gguf", llm=fake)

    result = gemma.translate("こんにちは", Context(project_name="Kaizen"))

    assert result.text == "nội dung dịch"
    assert fake.messages[1]["content"].count("Project: Kaizen") == 1
