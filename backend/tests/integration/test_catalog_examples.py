"""Verified examples reach the agent's catalog and prompt, cut down to what the user may see (Review Focus 4)."""

from datetime import date

import pytest
from sqlalchemy import select, update

from selectai.appdb.models import ConnectionAccess, User, VerifiedExample
from selectai.appdb.session import session_factory
from selectai.catalog.catalog import load_catalog
from selectai.catalog.examples import create_example
from selectai.config import get_settings
from selectai.connections.registry import AccessPolicy
from selectai.evals.run import make_env
from tests.fakes import FakeAnthropic
from tests.fixtures.agent import NO_RESULT_ANSWER, answer_msg
from tests.fixtures.api import ADMIN, STAFF, login, start, wait_for

pytestmark = pytest.mark.integration

OPEN = AccessPolicy(None, frozenset(), 5_000_000)
MILLS = ("Which mills are there?", "SELECT mill_code, name FROM mills")
COILS = ("Coils per mill?", "SELECT m.name, COUNT(*) FROM coils c JOIN mills m ON m.mill_id = c.mill_id GROUP BY 1")


@pytest.fixture
async def add(db, setup):
    """await add((question, sql), ...): verified examples on PLANT_DB, approved by the admin."""
    admin_id = await db.scalar(select(User.id).where(User.email == ADMIN))

    async def add(*examples) -> None:
        for question, sql in examples:
            await create_example(db, "plant_db", question, sql, "manual", admin_id)

    return add


async def questions(db, policy=OPEN) -> list[str]:
    return [e.question for e in (await load_catalog(db, "plant_db", policy)).examples]


async def test_an_example_is_loaded_with_its_sql_and_tables(db, add):
    await add(COILS)

    [entry] = (await load_catalog(db, "plant_db", OPEN)).examples

    assert (entry.question, entry.sql, entry.tables) == (*COILS, ["coils", "mills"])


@pytest.mark.parametrize(
    "policy",
    [
        AccessPolicy(frozenset({"mills"}), frozenset(), 5_000_000),
        AccessPolicy(None, frozenset({"coils.weight_t"}), 5_000_000),
    ],
    ids=["hidden-table", "denied-column"],
)
async def test_an_example_on_a_table_the_role_may_not_fully_see_is_left_out(db, add, policy):
    await add(COILS, MILLS)

    assert await questions(db) == [COILS[0], MILLS[0]]
    assert await questions(db, policy) == [MILLS[0]]


async def test_only_the_newest_examples_are_loaded_oldest_first(db, add, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_prompt_examples", 2)
    await add(("First?", "SELECT 1"), ("Second?", "SELECT 2"), ("Third?", "SELECT 3"))
    admin_id = await db.scalar(select(User.id).where(User.email == ADMIN))
    db.add(
        VerifiedExample(
            connection_id="quality_db",
            question="Rejects?",
            sql="SELECT 4",
            tables=[],
            source="manual",
            approved_by=admin_id,
        )
    )
    await db.commit()

    assert await questions(db) == ["Second?", "Third?"]


async def test_an_access_change_reaches_the_next_prompt(api, db, add):
    await add(COILS, MILLS)
    model = FakeAnthropic([answer_msg(NO_RESULT_ANSWER)] * 2)
    http = await api(model)
    await login(http, STAFF)

    await wait_for(http, await start(http), "answered", "failed")
    await db.execute(update(ConnectionAccess).where(ConnectionAccess.role == "staff").values(allowed_tables=["mills"]))
    await db.commit()
    await wait_for(http, await start(http), "answered", "failed")

    before, after = (request["system"][3]["text"] for request in model.requests)
    assert (COILS[0] in before, MILLS[0] in before) == (True, True)
    assert (COILS[0] in after, "coils" in after, MILLS[0] in after) == (False, False, True)


@pytest.mark.parametrize(("options", "loaded"), [({}, [MILLS[0]]), ({"use_examples": False}, [])])
async def test_an_eval_can_run_without_the_examples(db, add, options, loaded):
    await add(MILLS)

    env = await make_env(
        session_factory(db.bind), get_settings(), None, None, "plant_db", date(2026, 12, 20), 100_000, **options
    )

    assert [e.question for e in env.query.catalog.examples] == loaded
