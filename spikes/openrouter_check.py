"""Throwaway spike (Task 3): which Anthropic API features pass through OpenRouter?

Run from backend/ with the venv active:  python ..\\spikes\\openrouter_check.py
It makes about 12 small requests (well under $0.50) and ends with a summary table.
"""
import asyncio
import json
import sys

import anthropic

from selectai.config import get_settings

sys.stdout.reconfigure(errors="replace")  # model text may hold characters the console can't print

settings = get_settings()
MODEL = settings.agent_model

WEATHER_TOOL = {
    "name": "get_weather",
    "description": "Get the current weather for a city.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
        "additionalProperties": False,
    },
}
ANSWER_FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    },
}
WEATHER_QUESTION = [{"role": "user", "content": "What's the weather in Paris right now? Use the get_weather tool."}]
WEATHER_RESULT = '{"city": "Paris", "temp_c": 18, "conditions": "sunny"}'

results = []  # (check, passed, note, response.model)
spent = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def to_param_blocks(content) -> list[dict]:
    """Task 27's rules: turn SDK blocks into dicts that can be sent back unchanged."""
    out = []
    for b in content:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})
        elif b.type == "thinking":
            out.append({"type": "thinking", "thinking": b.thinking, "signature": b.signature})
        elif b.type == "redacted_thinking":
            out.append({"type": "redacted_thinking", "data": b.data})
        elif b.type == "tool_use":
            out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        else:
            out.append(b.model_dump(mode="json", exclude_none=True))
    return out


def track(response):
    u = response.usage
    spent["input"] += u.input_tokens or 0
    spent["output"] += u.output_tokens or 0
    spent["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
    spent["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
    return response


def label(passed):
    return "INCONCLUSIVE" if passed is None else ("PASS" if passed else "FAIL")


def record(check, passed, note, model=""):
    """passed is True, False, or None (inconclusive)."""
    results.append((check, passed, note, model))
    print(f"[{label(passed)}] {check}: {note}")


def describe_error(e: Exception) -> str:
    if isinstance(e, anthropic.APIStatusError):
        return f"HTTP {e.status_code}: {str(e.message)[:200]}"
    return f"{type(e).__name__}: {str(e)[:200]}"


def first_tool_use(response):
    return next((b for b in response.content if b.type == "tool_use"), None)


async def check_basic(client):
    r = track(await client.messages.create(
        model=MODEL, max_tokens=1024, output_config={"effort": "medium"},
        messages=[{"role": "user", "content": "Reply with one short sentence: what is 2 + 2?"}],
    ))
    print(f"    response.model = {r.model}")
    print(f"    response.usage = {r.usage}")
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    record("1 basic", bool(text), f"stop_reason={r.stop_reason}, text={text[:60]!r}", r.model)


async def check_strict_tool(client):
    r = track(await client.messages.create(
        model=MODEL, max_tokens=4096, output_config={"effort": "medium"},
        tools=[WEATHER_TOOL], messages=WEATHER_QUESTION,
    ))
    tool = first_tool_use(r)
    ok = r.stop_reason == "tool_use" and tool is not None and isinstance(tool.input.get("city"), str)
    record("2 strict tool", ok, f"stop_reason={r.stop_reason}, input={tool.input if tool else None}", r.model)


async def tool_conversation(client, question, effort, tool_result):
    """Ask, answer the tool call, ask again. Turn 1 is sent back exactly as returned (to_param_blocks).
    Returns (first, second); second is None if turn 1 made no tool call."""
    request = dict(
        model=MODEL, max_tokens=8192, tools=[WEATHER_TOOL],
        output_config={"effort": effort, "format": ANSWER_FORMAT},
    )
    first = track(await client.messages.create(**request, messages=question))
    tool = first_tool_use(first)
    if tool is None:
        return first, None
    messages = question + [
        {"role": "assistant", "content": to_param_blocks(first.content)},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool.id, "content": tool_result}]},
    ]
    second = track(await client.messages.create(**request, messages=messages))
    return first, second


async def check_structured_output(client):
    first, second = await tool_conversation(client, WEATHER_QUESTION, "medium", WEATHER_RESULT)
    if second is None:
        record("3 structured output + tools", False, f"no tool call in turn 1 (stop_reason={first.stop_reason})", first.model)
        return [b.type for b in first.content]
    text = next((b.text for b in second.content if b.type == "text"), "")
    try:
        answer = json.loads(text).get("answer")
    except (json.JSONDecodeError, AttributeError):
        answer = None
    record("3 structured output + tools", isinstance(answer, str), f"final text={text[:80]!r}", second.model)
    return [b.type for b in first.content]


async def check_thinking_replay(client):
    """Same shape as check 3, but a question that needs reasoning, at effort high, so turn 1 should hold
    thinking blocks. PASS needs thinking blocks AND an accepted exact replay that ends end_turn."""
    question = [{"role": "user", "content": (
        "Which city hosted the Summer Olympics held 4 years after the Seoul games? Work it out carefully, "
        "then call get_weather for that city's country's capital (not the host city itself) and tell me "
        "whether to pack an umbrella.")}]
    first, second = await tool_conversation(client, question, "high", '{"temp_c": 14, "conditions": "light rain"}')
    thinking = [b for b in first.content if b.type in ("thinking", "redacted_thinking")]
    sigs = [len(getattr(b, "signature", None) or getattr(b, "data", "") or "") for b in thinking]
    texts = [len(getattr(b, "thinking", "") or "") for b in thinking]
    detail = (f"turn 1 blocks {[b.type for b in first.content]}; thinking blocks: {len(thinking)}, "
              f"signature lengths {sigs}, thinking text lengths {texts}")
    if second is None:
        record("6 thinking replay", False, f"no tool call in turn 1; {detail}", first.model)
    elif not thinking:
        record("6 thinking replay", None, f"no thinking blocks to replay; turn 2 stop_reason={second.stop_reason}; {detail}", second.model)
    else:
        record("6 thinking replay", second.stop_reason == "end_turn", f"turn 2 stop_reason={second.stop_reason}; {detail}", second.model)


async def check_effort(client):
    tokens, model = {}, ""
    for effort in ("low", "high"):
        r = track(await client.messages.create(
            model=MODEL, max_tokens=4096, output_config={"effort": effort},
            messages=[{"role": "user", "content": "In two sentences, why do steel coils need to cool slowly?"}],
        ))
        tokens[effort], model = r.usage.output_tokens, r.model
    record("4 effort", True, f"output_tokens low={tokens['low']}, high={tokens['high']} (information only)", model)


async def check_caching(client):
    paragraph = (
        "Select AI answers plain-English questions about a steel plant's production and quality data. "
        "It writes one read-only SELECT statement, checks it against six guards, runs it, and explains "
        "the result in a few sentences with a table and a chart. Mills roll slabs into coils; each coil "
        "is weighed, inspected and either dispatched to a customer or scrapped. "
    )
    system = [{"type": "text", "text": paragraph * 90, "cache_control": {"type": "ephemeral"}}]  # roughly 8,000 tokens
    reads, writes, model = [], [], ""
    for _ in range(2):
        r = track(await client.messages.create(
            model=MODEL, max_tokens=512, output_config={"effort": "medium"}, system=system,
            messages=[{"role": "user", "content": "In five words, what does Select AI do?"}],
        ))
        reads.append(getattr(r.usage, "cache_read_input_tokens", 0) or 0)
        writes.append(getattr(r.usage, "cache_creation_input_tokens", 0) or 0)
        model = r.model
    record("5 prompt caching", reads[1] > 0, f"cache writes={writes}, cache reads={reads}", model)


async def check_fallbacks(client):
    r = track(await client.messages.create(
        model=MODEL, max_tokens=1024, output_config={"effort": "medium"},
        extra_body={"fallbacks": [{"model": settings.agent_fallback_model}]},
        messages=[{"role": "user", "content": "Reply with the single word: ok"}],
    ))
    record("7 fallbacks", True, f"accepted with fallback {settings.agent_fallback_model}; stop_reason={r.stop_reason}", r.model)


async def check_streaming(client, check3_types):
    events = 0
    async with client.messages.stream(
        model=MODEL, max_tokens=4096, tools=[WEATHER_TOOL],
        output_config={"effort": "medium", "format": ANSWER_FORMAT}, messages=WEATHER_QUESTION,
    ) as stream:
        async for _ in stream:
            events += 1
        final = track(await stream.get_final_message())
    types = [b.type for b in final.content]
    same = sorted(set(types)) == sorted(set(check3_types or []))
    record("8 streaming", events > 0 and same, f"{events} events; block types {types} vs check 3 {check3_types}", final.model)


async def run(name, coro):
    try:
        return await coro
    except Exception as e:  # a spike: any failure is a FAIL row, never a crash
        record(name, False, describe_error(e))


async def main():
    key = settings.openrouter_api_key.get_secret_value()
    if not key:
        sys.exit("OPENROUTER_API_KEY is empty. Put your OpenRouter key in the repo-root .env first.")
    client = anthropic.AsyncAnthropic(base_url=settings.openrouter_base_url, api_key=key)
    print(f"Model: {MODEL}   fallback: {settings.agent_fallback_model}   base URL: {settings.openrouter_base_url}\n")

    await run("1 basic", check_basic(client))
    await run("2 strict tool", check_strict_tool(client))
    check3_types = await run("3 structured output + tools", check_structured_output(client))
    await run("4 effort", check_effort(client))
    await run("5 prompt caching", check_caching(client))
    await run("6 thinking replay", check_thinking_replay(client))
    await run("7 fallbacks", check_fallbacks(client))
    await run("8 streaming", check_streaming(client, check3_types))

    cost = (spent["input"] * settings.price_input_per_mtok + spent["output"] * settings.price_output_per_mtok
            + spent["cache_read"] * settings.price_cache_read_per_mtok
            + spent["cache_write"] * settings.price_cache_write_per_mtok) / 1_000_000
    print("\nSUMMARY")
    print(f"{'Check':<30} {'Result':<12} {'response.model':<32} Note")
    for check, passed, note, model in sorted(results, key=lambda r: int(r[0].split()[0])):
        print(f"{check:<30} {label(passed):<12} {model:<32} {note}")
    print(f"\nTokens: {spent}. Estimated cost at the configured prices: ${cost:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
