import copy

import pytest
from anthropic.types import (
    RedactedThinkingBlock,
    ServerToolUseBlock,
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
)
from anthropic.types import Usage as SdkUsage

from selectai.agent.gateway import (
    Usage,
    build_request,
    call_model,
    to_param_blocks,
    with_cache_breakpoint,
)
from selectai.agent.specs import AnswerSpec, strict_schema
from selectai.agent.tools import TOOL_DEFINITIONS
from selectai.config import Settings

SYSTEM = [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}]


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def conversation() -> list[dict]:
    return [
        {"role": "user", "content": "How much scrap last week?"},
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "t1",
                    "name": "search_schema",
                    "input": {"terms": ["scrap"]},
                }
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "t1",
                    "content": "{}",
                    "is_error": False,
                },
                {
                    "type": "tool_result",
                    "tool_use_id": "t2",
                    "content": "{}",
                    "is_error": False,
                },
            ],
        },
    ]


def cached_blocks(messages: list[dict]) -> list[tuple[int, int]]:
    """(message index, block index) of every block that has cache_control."""
    return [
        (i, j)
        for i, m in enumerate(messages)
        if isinstance(m["content"], list)
        for j, block in enumerate(m["content"])
        if "cache_control" in block
    ]


def test_request_never_sets_sampling_thinking_or_tool_choice():
    request = build_request(SYSTEM, conversation(), settings())
    assert (
        not {"thinking", "temperature", "top_p", "top_k", "tool_choice"}
        & request.keys()
    )


def test_request_sets_effort_format_and_fallback():
    s = settings(agent_effort="high", agent_fallback_model="anthropic/claude-opus-5")
    request = build_request(SYSTEM, conversation(), s)
    assert request["output_config"]["effort"] == "high"
    assert request["output_config"]["format"] == {
        "type": "json_schema",
        "schema": strict_schema(AnswerSpec),
    }
    assert request["extra_body"] == {
        "fallbacks": [{"model": "anthropic/claude-opus-5"}]
    }


def test_cache_breakpoint_goes_on_the_last_block_only_and_leaves_the_input_alone():
    messages = conversation()
    before = copy.deepcopy(messages)
    out = with_cache_breakpoint(messages)
    assert messages == before
    assert cached_blocks(out) == [(2, 1)]
    assert out[2]["content"][1]["cache_control"] == {"type": "ephemeral"}


def test_cache_breakpoint_turns_string_content_into_a_text_block():
    out = with_cache_breakpoint([{"role": "user", "content": "Hello"}])
    assert out == [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "Hello",
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        }
    ]


def test_sdk_blocks_become_param_dicts_with_the_signature_kept():
    blocks = [
        ThinkingBlock(type="thinking", thinking="", signature="sig-1"),
        TextBlock(type="text", text="hi"),
        ToolUseBlock(
            type="tool_use", id="t1", name="run_sql", input={"sql": "SELECT 1"}
        ),
    ]
    assert to_param_blocks(blocks) == [
        {"type": "thinking", "thinking": "", "signature": "sig-1"},
        {"type": "text", "text": "hi"},
        {
            "type": "tool_use",
            "id": "t1",
            "name": "run_sql",
            "input": {"sql": "SELECT 1"},
        },
    ]


def test_cost_uses_the_price_settings():
    s = settings()
    assert Usage(input_tokens=1_000_000, output_tokens=1_000_000).cost_usd(
        s
    ) == pytest.approx(24.0)
    assert Usage(cache_read_input_tokens=1_000_000).cost_usd(s) == pytest.approx(0.20)


# Beyond the plan's cases.


def test_request_passes_model_tokens_system_tools_and_cached_messages():
    s = settings(agent_model="anthropic/claude-sonnet-5.5", agent_max_tokens=1234)
    request = build_request(SYSTEM, conversation(), s)
    assert request["model"] == "anthropic/claude-sonnet-5.5"
    assert request["max_tokens"] == 1234
    assert request["system"] == SYSTEM
    assert request["tools"] == TOOL_DEFINITIONS
    assert request["messages"] == with_cache_breakpoint(conversation())


def test_request_leaves_out_fallbacks_when_none_is_set():
    assert "extra_body" not in build_request(
        SYSTEM, conversation(), settings(agent_fallback_model="")
    )


def test_redacted_thinking_and_other_blocks():
    other = ServerToolUseBlock(
        type="server_tool_use", id="s1", name="web_search", input={"query": "x"}
    )
    blocks = [RedactedThinkingBlock(type="redacted_thinking", data="abc"), other]
    assert to_param_blocks(blocks) == [
        {"type": "redacted_thinking", "data": "abc"},
        other.model_dump(mode="json", exclude_none=True),
    ]


def test_usage_adds_up_and_treats_missing_cache_counts_as_zero():
    usage = Usage()
    usage.add(
        SdkUsage(
            input_tokens=100,
            output_tokens=20,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=50,
        )
    )
    usage.add(
        SdkUsage(
            input_tokens=10,
            output_tokens=5,
            cache_read_input_tokens=300,
            cache_creation_input_tokens=None,
        )
    )
    assert usage == Usage(
        input_tokens=110,
        output_tokens=25,
        cache_read_input_tokens=300,
        cache_creation_input_tokens=50,
    )


def test_cache_writes_cost_the_write_price():
    assert Usage(cache_creation_input_tokens=1_000_000).cost_usd(
        settings()
    ) == pytest.approx(5.0)


class FakeStream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def __aiter__(self):
        for event in self.events:
            yield event

    async def get_final_message(self):
        return self.final


class FakeClient:
    def __init__(self, stream: FakeStream):
        self.messages = self
        self._stream = stream
        self.requests: list[dict] = []

    def stream(self, **kw):
        self.requests.append(kw)
        return self._stream


async def test_call_model_streams_events_and_returns_the_final_message():
    final = object()
    client = FakeClient(FakeStream(["e1", "e2"], final))
    seen = []

    async def on_event(event):
        seen.append(event)

    request = {"model": "m", "max_tokens": 10}
    assert await call_model(client, request, on_event) is final
    assert seen == ["e1", "e2"]
    assert client.requests == [request]


async def test_call_model_works_without_an_event_handler():
    final = object()
    assert await call_model(FakeClient(FakeStream(["e1"], final)), {}) is final


def test_answer_now_rules_out_tool_calls_and_changes_nothing_else():
    request = build_request(SYSTEM, conversation(), settings(), answer_now=True)
    assert request.pop("tool_choice") == {"type": "none"}
    # The tools stay in the request: the history has calls to them, and the cached prompt starts with them.
    assert request == build_request(SYSTEM, conversation(), settings())
