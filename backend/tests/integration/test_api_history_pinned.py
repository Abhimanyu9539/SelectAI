"""GET /conversations?type=pinned: the history list by which answers are on a dashboard.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import pytest

from tests.fakes import FakeAnthropic
from tests.fixtures.api import ADMIN, login
from tests.fixtures.dashboards import make_dashboard, user_by_email
from tests.integration.test_api_history_filter import LINE, answer_showing, asked, kinds
from tests.integration.test_api_pin import pin
from tests.integration.test_api_saved_queries import save

pytestmark = pytest.mark.integration


@pytest.fixture
async def dashboard(db, setup):
    """The admin's empty PLANT_DB dashboard."""
    return await make_dashboard(db, await user_by_email(db, ADMIN))


async def signed_in(api, conversations: int):
    http = await api(FakeAnthropic(answer_showing(LINE) * conversations))
    await login(http, ADMIN)
    return http


async def test_pinned_lists_only_conversations_with_a_report(api, dashboard):
    http = await signed_in(api, 3)
    pinned, saved, _ = [await asked(http) for _ in range(3)]
    r = await pin(http, dashboard, conversation_id=pinned, turn=1)
    assert r.status_code == 201, r.text
    await save(http, saved)  # a saved query that is on no dashboard

    assert await kinds(http, type="pinned") == {pinned: "chart"}
    assert await kinds(http, type="pinned", connection_id="quality_db") == {}

    assert (await http.delete(f"/reports/{r.json()['id']}")).status_code == 204
    assert await kinds(http, type="pinned") == {}


async def test_a_conversation_pinned_twice_is_listed_once_until_both_reports_are_gone(api, dashboard):
    http = await signed_in(api, 1)
    cid = await asked(http)
    from_answer = await pin(http, dashboard, conversation_id=cid, turn=1)
    from_saved = await pin(http, dashboard, saved_query_id=(await save(http, cid))["id"])

    listed = (await http.get("/conversations", params={"type": "pinned"})).json()
    assert [c["id"] for c in listed] == [cid]

    await http.delete(f"/reports/{from_answer.json()['id']}")
    assert await kinds(http, type="pinned") == {cid: "chart"}
    await http.delete(f"/reports/{from_saved.json()['id']}")
    assert await kinds(http, type="pinned") == {}
