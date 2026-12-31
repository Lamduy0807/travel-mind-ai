import asyncio
import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from travelmind.config import Settings
from travelmind.llm import ClaudeClient, FakeLLMClient, LLMError, LLMReply
from travelmind.llm.pricing import estimate_cost


class Answer(BaseModel):
    city: str
    guests: int


Handler = Callable[[httpx2.Request], httpx2.Response]
GOOD = '{"city": "Da Lat", "guests": 5}'


def message(text: str = GOOD, stop: str = "end_turn", **usage: Any) -> httpx2.Response:
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 100} | usage,
    }
    return httpx2.Response(200, json=body)


def failure(status: int) -> httpx2.Response:
    body = {"type": "error", "error": {"type": "api_error", "message": "boom"}}
    return httpx2.Response(status, json=body, headers={"retry-after-ms": "1"})


class Server:
    """Plays back responses and keeps the request bodies. No network is used."""

    def __init__(self, *responses: httpx2.Response | Exception) -> None:
        self.responses = list(responses)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def client(server: Server, *, retries: int = 0, model: str = "claude-opus-5-6") -> ClaudeClient:
    sdk = anthropic.AsyncAnthropic(
        api_key="test-key",
        base_url="https://api.test.invalid",
        max_retries=retries,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(server)),
    )
    return ClaudeClient(sdk, model=model)


def ask(llm: ClaudeClient) -> LLMReply[Answer]:
    return asyncio.run(llm.generate(purpose="test", system="s", prompt="p", output_type=Answer))


def test_returns_validated_output_and_cost() -> None:
    server = Server(message())
    llm = client(server)

    reply = ask(llm)

    assert reply.output == Answer(city="Da Lat", guests=5)
    assert reply.calls[0].cost_usd == Decimal("0.006")  # 1000 x $4 + 100 x $20, per million
    assert llm.usage.total_cost_usd == Decimal("0.006")
    body = server.bodies[0]
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert body["fallbacks"] == "default"


def test_model_without_fallback_sends_none() -> None:
    server = Server(message())

    ask(client(server, model="claude-haiku-5-5"))

    assert "fallbacks" not in server.bodies[0]


@pytest.mark.failure
def test_repairs_invalid_output_once() -> None:
    server = Server(message('{"city": "Da Lat"}'), message())
    llm = client(server)

    reply = ask(llm)

    assert [call.outcome for call in reply.calls] == ["invalid_output", "ok"]
    assert "guests: Field required" in server.bodies[1]["messages"][0]["content"]
    assert llm.usage.total_cost_usd == Decimal("0.012")


@pytest.mark.failure
def test_gives_up_after_one_repair() -> None:
    llm = client(Server(message("not json"), message("not json")))

    with pytest.raises(LLMError, match="no usable answer"):
        ask(llm)

    assert len(llm.usage.records) == 2


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_does_not_retry_refusal_or_length_limit(stop: str) -> None:
    server = Server(message(stop=stop))
    llm = client(server)

    with pytest.raises(LLMError, match=stop):
        ask(llm)

    assert len(server.bodies) == 1
    assert llm.usage.total_cost_usd > 0  # still billed, so still recorded


def test_retries_a_server_error() -> None:
    server = Server(failure(500), message())

    assert ask(client(server, retries=1)).output.guests == 5
    assert len(server.bodies) == 2


@pytest.mark.failure
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (failure(500), "HTTP 500"),
        (failure(401), "rejected the key"),
        (failure(429), "limit reached"),
        (httpx2.ReadTimeout("slow"), "timed out"),
        (httpx2.ConnectError("down"), "could not reach"),
    ],
)
def test_reports_failures_clearly(response: httpx2.Response | Exception, expected: str) -> None:
    llm = client(Server(response))

    with pytest.raises(LLMError, match=expected):
        ask(llm)

    assert llm.usage.unpriced_calls == 1


def test_explains_an_empty_credit_balance() -> None:
    body = {
        "type": "error",
        "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"},
    }

    with pytest.raises(LLMError, match="no credit"):
        ask(client(Server(httpx2.Response(400, json=body))))


def test_fallback_is_billed_per_model() -> None:
    tokens = {"input_tokens": 1000, "output_tokens": 100}
    iterations = [
        {"type": "message", "model": "claude-opus-5-6"} | tokens,
        {"type": "fallback_message", "model": "claude-opus-4-8"} | tokens,
    ]

    reply = ask(client(Server(message(iterations=iterations))))

    assert reply.calls[0].input_tokens == 2000
    assert reply.calls[0].cost_usd == Decimal("0.0135")


def test_default_model_is_priced() -> None:
    default = Settings.model_fields["llm_model"].default

    assert estimate_cost(default, input_tokens=1000, output_tokens=100) == Decimal("0.00015")


def test_unknown_model_has_no_cost() -> None:
    assert estimate_cost("some-new-model", input_tokens=1, output_tokens=1) is None


def test_fake_client_needs_no_key() -> None:
    fake = FakeLLMClient([{"city": "Hue", "guests": 2}, LLMError("down")])
    call = fake.generate(purpose="test", system="s", prompt="p", output_type=Answer)

    assert asyncio.run(call).output.city == "Hue"
    with pytest.raises(LLMError, match="down"):
        asyncio.run(fake.generate(purpose="t", system="s", prompt="p", output_type=Answer))
    assert [request.purpose for request in fake.requests] == ["test", "t"]


@pytest.mark.failure
def test_retries_after_a_timeout() -> None:
    server = Server(httpx2.ReadTimeout("slow"), message())

    assert ask(client(server, retries=1)).output.guests == 5
    assert len(server.bodies) == 2
