"""Admins keep verified examples: promoted from a rated answer or a saved query, or written by hand.

Turns run on the real QueryService and PLANT_DB; only the model is scripted.
"""

import uuid

import pytest
from sqlalchemy import delete, func, select, update

from selectai.appdb.models import ConnectionAccess, QueryRun, User, VerifiedExample
from tests.fakes import FakeAnthropic, msg
from tests.fixtures.agent import NO_RESULT_ANSWER, QUESTION, SQL, answer_msg, tool_use
from tests.fixtures.answers import GOOD_ANSWER
from tests.fixtures.api import ADMIN, OTHER, STAFF, answer_with_last_result, login, start, wait_for

pytestmark = pytest.mark.integration

TURN = [msg(tool_use("t1", "run_sql", sql=SQL), stop_reason="tool_use"), answer_with_last_result(GOOD_ANSWER)]
MILLS = "SELECT mill_code, name FROM mills"
JOIN = (
    "WITH big AS (SELECT * FROM Coils WHERE weight_t > 20) SELECT m.name, COUNT(*) FROM mills m "
    "JOIN big ON big.mill_id = m.mill_id GROUP BY m.name"
)
NO_SQL = {"detail": "This answer has no SQL to promote."}
NOT_FOUND = {"detail": "Verified example not found."}


async def client(api, email=ADMIN, script=()):
    http = await api(FakeAnthropic([*script]))
    await login(http, email)
    return http


async def rated(http, rating="up") -> tuple[str, str]:
    """A conversation of the signed-in user with turn 1 answered and rated: its id and the feedback's id."""
    cid = await start(http)
    body = (await wait_for(http, cid, "answered", "failed")).json()
    assert body["status"] == "answered", body["error"]
    r = await http.post("/feedback", json={"conversation_id": cid, "turn": 1, "rating": rating})
    assert r.status_code == 200, r.text
    return cid, r.json()["id"]


async def add(http, question="Which mills are there?", sql=MILLS) -> dict:
    r = await http.post("/verified-examples", json={"connection_id": "plant_db", "question": question, "sql": sql})
    assert r.status_code == 201, r.text
    return r.json()


async def examples(http, connection_id="plant_db") -> list[dict]:
    r = await http.get("/verified-examples", params={"connection_id": connection_id})
    assert r.status_code == 200, r.text
    return r.json()


async def user_id(db, email) -> str:
    return str(await db.scalar(select(User.id).where(User.email == email)))


async def test_a_thumbs_up_answer_is_promoted(api, db, setup):
    http = await client(api, STAFF, TURN)
    _, feedback_id = await rated(http)
    await login(http, ADMIN)

    r = await http.post(f"/verified-examples/from-feedback/{feedback_id}", json={})

    assert r.status_code == 201
    row = r.json()
    assert row == {
        "id": row["id"],
        "connection_id": "plant_db",
        "question": QUESTION,
        "sql": SQL,
        "tables": ["daily_production"],
        "source": "feedback",
        "approved_by": await user_id(db, ADMIN),
        "created_at": row["created_at"],
    }
    assert await examples(http) == [row]


async def test_an_edited_answer_is_promoted_with_the_edited_sql(api, setup):
    http = await client(api, ADMIN, TURN)
    cid, feedback_id = await rated(http)
    edit = {"connection_id": "plant_db", "sql": MILLS, "conversation_id": cid, "turn": 1}
    assert (await http.post("/queries/run", json=edit)).json()["status"] == "ok"

    row = (await http.post(f"/verified-examples/from-feedback/{feedback_id}", json={})).json()

    assert (row["question"], row["sql"], row["tables"]) == (QUESTION, MILLS, ["mills"])


async def test_an_answer_is_promoted_with_a_correction(api, setup):
    http = await client(api, ADMIN, TURN)
    _, feedback_id = await rated(http, "down")
    url = f"/verified-examples/from-feedback/{feedback_id}"

    refused = await http.post(url, json={"sql": "DELETE FROM mills"})
    after_refusal = await examples(http)
    row = (await http.post(url, json={"question": " Which mills? ", "sql": MILLS})).json()

    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Only SELECT queries are allowed")
    assert after_refusal == []
    assert (row["question"], row["sql"], row["tables"]) == ("Which mills?", MILLS, ["mills"])


async def test_an_answer_without_sql_needs_some(api, setup):
    http = await client(api, ADMIN, [answer_msg(NO_RESULT_ANSWER)])
    _, feedback_id = await rated(http)
    url = f"/verified-examples/from-feedback/{feedback_id}"

    without = await http.post(url, json={})
    given = await http.post(url, json={"sql": MILLS})

    assert (without.status_code, without.json()) == (409, NO_SQL)
    assert (given.status_code, given.json()["sql"]) == (201, MILLS)


async def test_an_answer_whose_query_was_purged_has_no_sql(api, db, setup):
    http = await client(api, ADMIN, TURN)
    _, feedback_id = await rated(http)
    await db.execute(delete(QueryRun))
    await db.commit()

    r = await http.post(f"/verified-examples/from-feedback/{feedback_id}", json={})

    assert (r.status_code, r.json()) == (409, NO_SQL)


async def test_a_saved_query_is_promoted(api, setup):
    http = await client(api, ADMIN, TURN)
    cid, _ = await rated(http)
    saved = (await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})).json()
    url = f"/verified-examples/from-saved-query/{saved['id']}"

    as_saved = await http.post(url, json={})
    corrected = await http.post(url, json={"question": "Which mills?", "sql": MILLS})
    await login(http, OTHER)
    not_theirs = await http.post(url, json={})

    assert [r.status_code for r in (as_saved, corrected)] == [201, 201]
    fields = ("question", "sql", "tables", "source")
    assert [as_saved.json()[f] for f in fields] == [QUESTION, SQL, ["daily_production"], "saved_query"]
    assert [corrected.json()[f] for f in fields] == ["Which mills?", MILLS, ["mills"], "saved_query"]
    assert (not_theirs.status_code, not_theirs.json()) == (404, {"detail": "Saved query not found."})


async def test_an_example_written_by_hand(api, setup):
    http = await client(api)

    row = await add(http, "  Heavy coils per mill?  ", JOIN)

    assert (row["question"], row["sql"], row["source"]) == ("Heavy coils per mill?", JOIN, "manual")
    assert row["tables"] == ["coils", "mills"]  # without the CTE, in lower case and sorted


async def test_an_example_is_checked_against_the_whole_database(api, db, setup):
    """An admin's own restrictions don't count: who may see an example is decided when the prompt is built."""
    await db.execute(update(ConnectionAccess).values(allowed_tables=["coils"], denied_columns=["mills.name"]))
    await db.commit()
    http = await client(api)

    assert (await add(http))["tables"] == ["mills"]


@pytest.mark.parametrize(
    ("fields", "status", "detail"),
    [
        ({"sql": "SELECT * FROM coilz"}, 422, "Table 'coilz' isn't available"),
        ({"sql": "SELECT * FROM pg_catalog.pg_user"}, 422, "Table 'pg_catalog.pg_user' isn't available"),
        ({"sql": "DROP TABLE mills"}, 422, "Only SELECT queries are allowed"),
        ({"sql": " "}, 422, "The SQL is empty"),
        ({"connection_id": "nope"}, 404, "That database isn't available."),
    ],
)
async def test_a_bad_example_is_refused(api, setup, fields, status, detail):
    http = await client(api)
    body = {"connection_id": "plant_db", "question": "Which mills are there?", "sql": MILLS}

    r = await http.post("/verified-examples", json={**body, **fields})

    assert r.status_code == status
    assert r.json()["detail"].startswith(detail)
    assert await examples(http) == []


async def test_changing_an_example_checks_it_again(api, db, setup):
    http = await client(api)
    first, second = await add(http), await add(http, "Coils?", "SELECT coil_id FROM coils")
    await login(http, OTHER)
    url = f"/verified-examples/{first['id']}"

    refused = await http.put(url, json={"question": "Mills?", "sql": "DELETE FROM mills"})
    blank = await http.put(url, json={"question": " ", "sql": MILLS})
    unchanged = await examples(http)
    changed = await http.put(url, json={"question": " Heavy coils? ", "sql": JOIN})

    assert (refused.status_code, blank.status_code) == (422, 422)
    assert unchanged == [first, second]
    assert changed.status_code == 200
    expected = {
        **first,
        "question": "Heavy coils?",
        "sql": JOIN,
        "tables": ["coils", "mills"],
        "approved_by": await user_id(db, OTHER),
    }
    assert changed.json() == expected
    assert await examples(http) == [expected, second]  # still sorted by id


async def test_the_list_has_one_database(api, db, setup):
    http = await client(api)
    row = await add(http)
    db.add(
        VerifiedExample(
            connection_id="quality_db",
            question="Rejects?",
            sql="SELECT 1",
            tables=[],
            source="manual",
            approved_by=uuid.UUID(row["approved_by"]),
        )
    )
    await db.commit()

    assert await examples(http) == [row]
    assert [e["question"] for e in await examples(http, "quality_db")] == ["Rejects?"]


async def test_delete(api, setup):
    http = await client(api)
    first, second = await add(http), await add(http)

    r = await http.delete(f"/verified-examples/{first['id']}")

    assert r.status_code == 204
    assert await examples(http) == [second]


async def test_unknown_ids_give_404(api, setup):
    http = await client(api)

    changed = await http.put("/verified-examples/999", json={"question": "Mills?", "sql": MILLS})
    deleted = await http.delete("/verified-examples/999")
    feedback = await http.post(f"/verified-examples/from-feedback/{uuid.uuid4()}", json={})
    saved = await http.post(f"/verified-examples/from-saved-query/{uuid.uuid4()}", json={})

    assert (changed.status_code, changed.json()) == (404, NOT_FOUND)
    assert (deleted.status_code, deleted.json()) == (404, NOT_FOUND)
    assert (feedback.status_code, feedback.json()) == (404, {"detail": "Feedback not found."})
    assert (saved.status_code, saved.json()) == (404, {"detail": "Saved query not found."})


async def test_only_admins_reach_the_examples(api, db, setup):
    http = await client(api, STAFF, TURN)
    cid, feedback_id = await rated(http)
    saved = (await http.post("/saved-queries", json={"conversation_id": cid, "turn": 1})).json()
    await login(http, ADMIN)
    id = (await add(http))["id"]

    async def responses() -> list:
        return [
            await http.get("/verified-examples", params={"connection_id": "plant_db"}),
            await http.post("/verified-examples", json={"connection_id": "plant_db", "question": "Q", "sql": MILLS}),
            await http.post(f"/verified-examples/from-feedback/{feedback_id}", json={}),
            await http.post(f"/verified-examples/from-saved-query/{saved['id']}", json={}),
            await http.put(f"/verified-examples/{id}", json={"question": "Q", "sql": MILLS}),
            await http.delete(f"/verified-examples/{id}"),
        ]

    await login(http, STAFF)
    as_staff = await responses()
    http.cookies.clear()
    signed_out = await responses()

    assert [(r.status_code, r.text) for r in as_staff] == [(403, '{"detail":"Only admins can do this."}')] * 6
    assert [r.status_code for r in signed_out] == [401] * 6
    assert await db.scalar(select(func.count()).select_from(VerifiedExample)) == 1
