import httpx
import pytest

from translate.gateway import GatewayClient, GatewayError
from translate.prompt import Context


def make_client(handler, *, api_key="test-key"):
    transport = httpx.MockTransport(handler)
    return GatewayClient(
        "http://gateway.test/api/v1",
        "model-name",
        None,
        1000,
        transport=transport,
        api_key=api_key,
    )


def test_gateway_success_posts_chat_completion():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        body = httpx.Response(
            200,
            json={"choices": [{"message": {"content": "xin chào"}}]},
        )
        return body

    client = make_client(handler)
    result = client.translate("こんにちは", Context(project_name="Gateway"))

    assert seen["url"] == "http://gateway.test/api/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert result.text == "xin chào"


def test_gateway_raises_on_500():
    client = make_client(lambda _request: httpx.Response(500, text="boom"))

    with pytest.raises(GatewayError):
        client.translate("こんにちは", Context())


def test_gateway_raises_on_timeout():
    def handler(_request):
        raise httpx.TimeoutException("timeout")

    client = make_client(handler)

    with pytest.raises(GatewayError, match="timeout"):
        client.translate("こんにちは", Context())


def test_gateway_raises_on_empty_content():
    client = make_client(
        lambda _request: httpx.Response(
            200,
            json={"choices": [{"message": {"content": "   "}}]},
        )
    )

    with pytest.raises(GatewayError, match="empty response"):
        client.translate("こんにちは", Context())


def test_gateway_requires_api_key():
    client = make_client(lambda _request: httpx.Response(200), api_key="")

    with pytest.raises(GatewayError, match="missing MT_GATEWAY_API_KEY"):
        client.translate("こんにちは", Context())
