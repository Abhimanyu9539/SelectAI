"""One real insight through OpenRouter. Costs money: run with `pytest -m live`."""

import pytest

from selectai.agent.gateway import make_client
from selectai.config import get_settings
from selectai.dashboards.insight import write_insight
from selectai.query.results import build_result
from selectai.query.runner import run_select

pytestmark = pytest.mark.live

DOWNTIME = (
    "SELECT m.name, SUM(d.duration_min) AS minutes FROM downtime_events d JOIN mills m ON m.mill_id = d.mill_id"
    " GROUP BY m.name"
)


async def test_one_real_insight():
    settings = get_settings()
    if not settings.openrouter_api_key.get_secret_value():
        pytest.skip("No OPENROUTER_API_KEY in .env")
    raw = run_select(settings.plant_db_ro_url, DOWNTIME, timeout_s=30, max_rows=settings.row_cap)
    result = build_result(raw.columns, raw.rows, raw.truncated, raw.duration_s)

    async with make_client(settings) as client:
        insight = await write_insight(client, "Downtime per mill", None, result, settings)

    print(f"rows={result.rows}\ninsight={insight!r}")
    assert 1 <= len(insight) <= 201
    assert "\n" not in insight and "SELECT" not in insight
