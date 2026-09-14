"""One real model call through OpenRouter. Costs money: run with `pytest -m live`."""

import pytest

from selectai.agent.gateway import build_request, call_model, make_client
from selectai.agent.prompts import build_system
from selectai.config import get_settings
from tests.fixtures.catalog import catalog_from_files

pytestmark = pytest.mark.live


async def test_one_real_call_through_openrouter():
    settings = get_settings()
    if not settings.openrouter_api_key.get_secret_value():
        pytest.skip("No OPENROUTER_API_KEY in .env")

    events = []

    async def on_event(event):
        events.append(event)

    messages = [
        {
            "role": "user",
            "content": "Which tools do you have? Answer in the answer format with result_id null.",
        }
    ]
    request = build_request(
        build_system(catalog_from_files("plant_db")), messages, settings
    )
    response = await call_model(make_client(settings), request, on_event)

    print(
        f"model={response.model} stop_reason={response.stop_reason} usage={response.usage}"
    )
    assert response.stop_reason in {"end_turn", "tool_use"}
    assert response.usage.input_tokens > 0
    assert events  # the stream delivered events
    # The tools and system prompt are over the cache minimum, so this call writes the cache or reads it.
    assert (response.usage.cache_creation_input_tokens or 0) + (
        response.usage.cache_read_input_tokens or 0
    ) > 0
