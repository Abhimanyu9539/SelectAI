"""GET /conversations?type=charts|tables: the history list by what the latest answer shows.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import pytest

from tests.fakes import FakeAnthropic
from tests.fixtures.agent import happy_script
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, CLARIFY, answer_with_last_result, login, start, wait_for

pytestmark = pytest.mark.integration

LINE = GOOD_ANSWER["chart"]
AS_TABLE = {**LINE, "type": "table"}


def answer_showing(chart) -> list:
    """The model's replies for one turn: it runs a query, then answers with this chart."""
    return [*happy_script()[:2], answer_with_last_result({**GOOD_ANSWER, "chart": chart})]


async def asked(http) -> str:
    cid = await start(http)
    await wait_for(http, cid, "answered", "awaiting_clarification")
    return cid


async def kinds(http, **params) -> dict[str, str | None]:
    """Each listed conversation's kind, by id."""
    r = await http.get("/conversations", params=params)
    assert r.status_code == 200, r.text
    return {c["id"]: c["kind"] for c in r.json()}


async def test_type_lists_only_charts_or_only_tables(api, setup):
    http = await api(
        FakeAnthropic([*answer_showing(LINE), *answer_showing(None), *answer_showing(AS_TABLE), CLARIFY])
    )
    await login(http, ADMIN)
    line, no_chart, as_table, waiting = [await asked(http) for _ in range(4)]

    assert await kinds(http, type="charts") == {line: "chart"}
    assert await kinds(http, type="tables") == {no_chart: "table", as_table: "table"}
    assert await kinds(http) == {line: "chart", no_chart: "table", as_table: "table", waiting: None}
    assert await kinds(http, type="charts", connection_id="quality_db") == {}


async def test_type_goes_by_select_ais_latest_answer(api, setup):
    http = await api(FakeAnthropic([*answer_showing(LINE), *answer_showing(None)]))
    await login(http, ADMIN)
    cid = await asked(http)

    # A chart the user saved in the settings panel doesn't count.
    r = await http.put(f"/conversations/{cid}/turns/1/chart", json=AS_TABLE)
    assert r.status_code == 200, r.text
    assert await kinds(http, type="charts") == {cid: "chart"}

    r = await http.post(f"/conversations/{cid}/messages", json={"question": "And as a list?"})
    assert r.status_code == 202
    await wait_for(http, cid, "answered")
    assert await kinds(http, type="charts") == {}
    assert await kinds(http, type="tables") == {cid: "table"}


async def test_an_unknown_type_gives_422(api, setup):
    http = await api()
    await login(http, ADMIN)

    assert (await http.get("/conversations", params={"type": "pinned"})).status_code == 422
