"""Claude API implementation of LLMClient."""

import time
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError

from travelmind.config import Effort, Settings
from travelmind.llm.base import LLMError, LLMReply
from travelmind.llm.pricing import WEB_SEARCH_PRICE, estimate_cost
from travelmind.llm.usage import CallRecord, UsageLog

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models whose safety refusals can be retried on another model by the API itself.
MODELS_WITH_FALLBACK = frozenset({"claude-opus-5-6", "claude-sonnet-5-6", "claude-sonnet-5-5"})
# One first attempt and one repair.
MAX_ATTEMPTS = 2
# A long server-side tool turn can pause and be resumed this many times.
MAX_CONTINUATIONS = 2


class ClaudeClient:
    def __init__(
        self,
        sdk: anthropic.AsyncAnthropic,
        *,
        model: str,
        effort: Effort = "medium",
        usage: UsageLog | None = None,
    ) -> None:
        self._sdk = sdk
        self.model = model
        self.effort: Effort = effort
        self.usage = usage if usage is not None else UsageLog()

    @classmethod
    def from_settings(cls, settings: Settings) -> "ClaudeClient":
        key = settings.anthropic_api_key
        sdk = anthropic.AsyncAnthropic(
            api_key=key.get_secret_value() if key and key.get_secret_value() else None,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
        return cls(sdk, model=settings.llm_model, effort=settings.llm_effort)

    async def generate[OutputT: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        prompt: str,
        output_type: type[OutputT],
        max_tokens: int = 16000,
        effort: Effort | None = None,
    ) -> LLMReply[OutputT]:
        schema = anthropic.transform_schema(output_type)
        calls: list[CallRecord] = []
        content = prompt
        problem = ""

        for _ in range(MAX_ATTEMPTS):
            started = time.perf_counter()
            try:
                response = await self._request(
                    system=system,
                    content=content,
                    schema=schema,
                    max_tokens=max_tokens,
                    effort=effort or self.effort,
                )
            except anthropic.AnthropicError as error:
                self._record_failure(purpose, started, type(error).__name__)
                raise LLMError(_describe(error)) from error

            text = "".join(block.text for block in response.content if block.type == "text")
            output: OutputT | None = None
            if response.stop_reason == "end_turn":
                try:
                    output = output_type.model_validate_json(text)
                    outcome = "ok"
                except ValidationError as error:
                    outcome = "invalid_output"
                    # Field locations and messages only, without echoing the input values.
                    problem = "; ".join(
                        f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                        for e in error.errors(include_url=False, include_input=False)
                    )
            else:
                outcome = str(response.stop_reason)
                problem = f"the reply stopped with {response.stop_reason}"

            record = self._record(purpose, started, outcome, response)
            calls.append(record)
            if output is not None:
                return LLMReply(output=output, calls=tuple(calls))
            # A refusal or a length limit would only happen again.
            if outcome not in ("invalid_output", "schema_enforcement_failed"):
                break
            content = (
                f"{prompt}\n\nYour previous answer was rejected: {problem}\n"
                "Answer again, correcting this."
            )

        raise LLMError(f"no usable answer for {purpose}: {problem}")

    async def web_search(
        self,
        *,
        purpose: str,
        system: str,
        prompt: str,
        max_searches: int,
        max_tokens: int = 4000,
    ) -> tuple[list[Any], tuple[CallRecord, ...]]:
        """Let the model search the web. Returns the reply blocks and the call records."""
        messages: list[Any] = [{"role": "user", "content": prompt}]
        content: list[Any] = []
        calls: list[CallRecord] = []
        tool = {
            "type": "web_search_20260318",
            "name": "web_search",
            "max_uses": max_searches,
            "allowed_callers": ["direct"],
        }
        for _ in range(1 + MAX_CONTINUATIONS):
            started = time.perf_counter()
            try:
                response = await self._send(
                    system=system,
                    messages=messages,
                    max_tokens=max_tokens,
                    output_config={"effort": "low"},
                    tools=[tool],
                )
            except anthropic.AnthropicError as error:
                self._record_failure(purpose, started, type(error).__name__)
                raise LLMError(_describe(error)) from error
            stop = str(response.stop_reason)
            calls.append(self._record(purpose, started, stop, response))
            content.extend(response.content)
            if stop == "end_turn":
                return content, tuple(calls)
            if stop != "pause_turn":
                break
            messages = [*messages, {"role": "assistant", "content": response.content}]
        raise LLMError(f"web search stopped with {stop}")

    async def _request(
        self,
        *,
        system: str,
        content: str,
        schema: dict[str, Any],
        max_tokens: int,
        effort: Effort,
    ) -> Any:
        return await self._send(
            system=system,
            messages=[{"role": "user", "content": content}],
            max_tokens=max_tokens,
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )

    async def _send(self, **request: Any) -> Any:
        if self.model in MODELS_WITH_FALLBACK:
            request |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        return await self._sdk.beta.messages.create(model=self.model, **request)

    def _record(self, purpose: str, started: float, outcome: str, response: Any) -> CallRecord:
        # With a fallback, each model that ran is listed separately and billed at its own price.
        parts = response.usage.iterations or [response.usage]
        totals = [0, 0, 0, 0]
        cost = None
        costs = []
        for part in parts:
            tokens = (
                part.input_tokens,
                part.output_tokens,
                part.cache_creation_input_tokens or 0,
                part.cache_read_input_tokens or 0,
            )
            totals = [a + b for a, b in zip(totals, tokens, strict=True)]
            costs.append(
                estimate_cost(
                    getattr(part, "model", None) or response.model,
                    input_tokens=tokens[0],
                    output_tokens=tokens[1],
                    cache_write_tokens=tokens[2],
                    cache_read_tokens=tokens[3],
                )
            )
        server_tools = response.usage.server_tool_use
        searches = server_tools.web_search_requests if server_tools else 0
        if all(c is not None for c in costs):
            cost = sum((c for c in costs if c is not None), searches * WEB_SEARCH_PRICE)
        record = CallRecord(
            purpose=purpose,
            model=response.model,
            outcome=outcome,
            duration_ms=_elapsed_ms(started),
            input_tokens=totals[0],
            output_tokens=totals[1],
            cache_write_tokens=totals[2],
            cache_read_tokens=totals[3],
            cost_usd=cost,
            web_searches=searches,
            request_id=getattr(response, "_request_id", None),
        )
        self.usage.add(record)
        return record

    def _record_failure(self, purpose: str, started: float, outcome: str) -> None:
        # No usage comes back from a failed request, so its cost is unknown, not zero.
        self.usage.add(
            CallRecord(
                purpose=purpose,
                model=self.model,
                outcome=outcome,
                duration_ms=_elapsed_ms(started),
            )
        )


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _describe(error: anthropic.AnthropicError) -> str:
    """A safe message: no request bodies, which may hold personal data."""
    if isinstance(error, anthropic.AuthenticationError):
        return "Claude API rejected the key; check ANTHROPIC_API_KEY in .env"
    if isinstance(error, anthropic.RateLimitError):
        return "Claude API rate or spending limit reached"
    if isinstance(error, anthropic.BadRequestError) and "credit balance" in error.message:
        return "Claude API account has no credit; add credits in the Claude Console"
    if isinstance(error, anthropic.APIStatusError):
        return f"Claude API returned HTTP {error.status_code} ({error.type})"
    if isinstance(error, anthropic.APITimeoutError):
        return "Claude API timed out"
    if isinstance(error, anthropic.APIConnectionError):
        return "could not reach the Claude API"
    return f"Claude client error: {type(error).__name__}"
