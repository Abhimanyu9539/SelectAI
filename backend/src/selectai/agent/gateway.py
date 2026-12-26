"""The one place that talks to the model: the client, the request, the streamed call, and the token bill.

Requests reach Claude through OpenRouter's Anthropic-compatible endpoint. They never send `thinking`,
`temperature`, `top_p`, `top_k` or a forced `tool_choice`, and always set the effort explicitly.
"""

import copy
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import anthropic

from selectai.agent.specs import AnswerSpec, strict_schema
from selectai.agent.tools import TOOL_DEFINITIONS
from selectai.config import Settings

ANSWER_SCHEMA = strict_schema(AnswerSpec)


def make_client(settings: Settings) -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(
        base_url=settings.openrouter_base_url,
        api_key=settings.openrouter_api_key.get_secret_value(),
        max_retries=2,
    )


def build_request(system: list[dict], messages: list[dict], settings: Settings, answer_now: bool = False) -> dict:
    """Keyword arguments for client.messages.stream. The final answer must match AnswerSpec.

    With `answer_now` the model can't call a tool, so its reply is the final answer. The tools and the system prompt
    are still read from the cache; the messages may not be.
    """
    request = {
        "model": settings.agent_model,
        "max_tokens": settings.agent_max_tokens,
        "system": system,
        "tools": TOOL_DEFINITIONS,
        "messages": with_cache_breakpoint(messages),
        "output_config": {
            "effort": settings.agent_effort,
            "format": {"type": "json_schema", "schema": ANSWER_SCHEMA},
        },
    }
    if answer_now:
        request["tool_choice"] = {"type": "none"}
    if settings.agent_fallback_model:
        request["extra_body"] = {
            "fallbacks": [{"model": settings.agent_fallback_model}]
        }
    return request


def with_cache_breakpoint(messages: list[dict]) -> list[dict]:
    """A copy with cache_control on the last block of the last message, so the history so far is cached.

    The stored history never holds cache_control: each request adds it to its own copy.
    """
    out = copy.deepcopy(messages)
    if out:
        last = out[-1]
        if isinstance(last["content"], str):
            last["content"] = [{"type": "text", "text": last["content"]}]
        last["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return out


def to_param_blocks(content: list) -> list[dict]:
    """The response's content blocks as plain dicts, to store and send back exactly as they came.

    Thinking blocks keep their signature: the API checks it when the history is sent back.
    """
    blocks = []
    for block in content:
        if block.type == "text":
            blocks.append({"type": "text", "text": block.text})
        elif block.type == "thinking":
            blocks.append(
                {
                    "type": "thinking",
                    "thinking": block.thinking,
                    "signature": block.signature,
                }
            )
        elif block.type == "redacted_thinking":
            blocks.append({"type": "redacted_thinking", "data": block.data})
        elif block.type == "tool_use":
            blocks.append(
                {
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                }
            )
        else:
            blocks.append(block.model_dump(mode="json", exclude_none=True))
    return blocks


@dataclass
class Usage:
    """Tokens used across the model calls of a turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def add(self, sdk_usage) -> None:
        """Add one response's usage. The SDK reports a cache count it has no value for as None."""
        self.input_tokens += sdk_usage.input_tokens or 0
        self.output_tokens += sdk_usage.output_tokens or 0
        self.cache_read_input_tokens += sdk_usage.cache_read_input_tokens or 0
        self.cache_creation_input_tokens += sdk_usage.cache_creation_input_tokens or 0

    def cost_usd(self, settings: Settings) -> float:
        return (
            self.input_tokens * settings.price_input_per_mtok
            + self.output_tokens * settings.price_output_per_mtok
            + self.cache_read_input_tokens * settings.price_cache_read_per_mtok
            + self.cache_creation_input_tokens * settings.price_cache_write_per_mtok
        ) / 1_000_000


async def call_model(
    client: anthropic.AsyncAnthropic,
    request: dict,
    on_event: Callable[[object], Awaitable[None]] | None = None,
) -> anthropic.types.Message:
    """One streamed model call. Each stream event goes to on_event; returns the complete message."""
    async with client.messages.stream(**request) as stream:
        async for event in stream:
            if on_event is not None:
                await on_event(event)
        return await stream.get_final_message()
