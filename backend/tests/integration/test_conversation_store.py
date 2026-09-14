"""ConversationStore against the test app database."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from selectai.agent.store import ConversationBusy, ConversationStore, StoredEvent
from selectai.appdb.models import AgentStep, Message, QueryRun, User
from selectai.appdb.session import session_factory
from selectai.config import get_settings
from selectai.connections.registry import seed_connections

pytestmark = pytest.mark.integration

QUESTION = "How much did Mill 3 produce yesterday?"
PENDING = {"tool_use_id": "toolu_1", "question": "Which mill?"}
RESTARTED = "Select AI restarted while answering. Ask again."


async def make_user(db, email: str) -> uuid.UUID:
    user = User(email=email, name="Test", password_hash="x", role="staff")
    db.add(user)
    await db.commit()
    return user.id


@pytest.fixture
async def store(db):
    await seed_connections(db, get_settings())
    return ConversationStore(session_factory(db.bind))


@pytest.fixture
async def user(db):
    return await make_user(db, "store@local.test")


async def answered(
    store, user, question=QUESTION, answer="Mill 3 made 412 tonnes."
) -> uuid.UUID:
    cid = await store.create(user, "plant_db", question)
    await store.finish(cid, {"answer": answer}, "Mill 3 output")
    return cid


async def count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def open_two_connections(store, cid) -> None:
    """Fill the pool with two connections, so two calls run side by side instead of one waiting to connect."""
    await asyncio.gather(store.get(cid), store.get(cid))


async def test_create_starts_a_running_first_turn(store, user):
    cid = await store.create(user, "plant_db", QUESTION)

    row = await store.get(cid)
    assert (row.status, row.turn) == ("running", 1)
    assert (row.user_id, row.connection_id) == (user, "plant_db")
    assert row.title == row.search_doc == QUESTION


async def test_the_placeholder_title_is_the_first_80_characters(store, user):
    cid = await store.create(user, "plant_db", "x" * 100)
    assert (await store.get(cid)).title == "x" * 80


async def test_messages_come_back_in_order(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    messages = [
        ("user", QUESTION),
        (
            "assistant",
            [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "search_schema",
                    "input": {"terms": ["mill"]},
                }
            ],
        ),
        ("user", [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}]),
    ]
    for role, content in messages:
        await store.append_message(cid, role, content)

    assert await store.load_messages(cid) == [
        {"role": role, "content": content} for role, content in messages
    ]


async def test_events_after_returns_only_later_events(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    seqs = [
        await store.add_event(cid, 1, t, {"n": n})
        for n, t in enumerate(["turn.started", "step.started", "step.finished"])
    ]

    assert seqs == [1, 2, 3]
    assert await store.events_after(cid, 1) == [
        StoredEvent(2, "step.started", {"n": 1}),
        StoredEvent(3, "step.finished", {"n": 2}),
    ]


async def test_only_one_of_two_follow_ups_begins(store, user):
    cid = await answered(store, user)
    await open_two_connections(store, cid)

    results = await asyncio.gather(
        store.begin_turn(cid, "And today?"),
        store.begin_turn(cid, "And today?"),
        return_exceptions=True,
    )

    assert [r for r in results if not isinstance(r, Exception)] == [2]
    assert [type(r) for r in results if isinstance(r, Exception)] == [ConversationBusy]
    row = await store.get(cid)
    assert (row.status, row.turn) == ("running", 2)


async def test_take_pending_hands_the_pending_out_once(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    await store.pause(cid, "awaiting_clarification", PENDING)
    assert (await store.get(cid)).status == "awaiting_clarification"

    assert await store.take_pending(cid, "awaiting_approval") is None
    assert await store.take_pending(cid, "awaiting_clarification") == PENDING
    assert await store.take_pending(cid, "awaiting_clarification") is None
    row = await store.get(cid)
    assert (row.status, row.pending) == ("running", None)


async def test_only_one_of_two_concurrent_resumes_gets_the_pending(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    await store.pause(cid, "awaiting_approval", PENDING)
    await open_two_connections(store, cid)

    results = await asyncio.gather(
        store.take_pending(cid, "awaiting_approval"),
        store.take_pending(cid, "awaiting_approval"),
    )

    assert sorted(results, key=lambda r: r is None) == [PENDING, None]


async def test_finish_names_the_conversation_only_on_the_first_turn(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    await store.finish(cid, {"answer": "Mill 3 made 412 tonnes."}, "Mill 3 output")

    row = await store.get(cid)
    assert (row.status, row.title, row.answer) == (
        "answered",
        "Mill 3 output",
        {"answer": "Mill 3 made 412 tonnes."},
    )

    await store.begin_turn(cid, "And the day before?")
    await store.finish(
        cid, {"answer": "Mill 3 made 398 tonnes."}, "Mill 3 output two days ago"
    )
    row = await store.get(cid)
    assert (row.title, row.answer) == (
        "Mill 3 output",
        {"answer": "Mill 3 made 398 tonnes."},
    )


async def test_fail_records_the_message(store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    await store.fail(cid, "The model call failed.")

    row = await store.get(cid)
    assert (row.status, row.error) == ("failed", "The model call failed.")


async def test_fail_stuck_running_fails_only_running_conversations(store, user):
    running = await store.create(user, "plant_db", QUESTION)
    done = await answered(store, user)

    assert await store.fail_stuck_running(RESTARTED) == 1
    row = await store.get(running)
    assert (row.status, row.error) == ("failed", RESTARTED)
    assert (await store.get(done)).status == "answered"


async def test_list_for_user_searches_questions_follow_ups_and_answers(db, store, user):
    in_question = await store.create(
        user, "plant_db", "Which mill had the most downtime last week?"
    )
    in_answer = await answered(
        store, user, answer="Mill 3 made 412 tonnes despite 6 hours of downtime."
    )
    in_follow_up = await answered(store, user, question="Average coil weight?")
    await store.begin_turn(in_follow_up, "Does downtime change it?")
    await store.create(user, "plant_db", "Average coil weight?")
    others = await store.create(
        await make_user(db, "other@local.test"), "plant_db", "Downtime by mill?"
    )

    found = {row.id for row in await store.list_for_user(user, "downtime", None)}

    assert found == {in_question, in_answer, in_follow_up}
    assert others not in {row.id for row in await store.list_for_user(user, None, None)}


async def test_list_for_user_filters_by_database_newest_first(store, user):
    first = await store.create(user, "plant_db", "first")
    second = await store.create(user, "quality_db", "second")
    third = await store.create(user, "plant_db", "third")

    assert [row.id for row in await store.list_for_user(user, None, None)] == [
        third,
        second,
        first,
    ]
    assert [row.id for row in await store.list_for_user(user, None, "plant_db")] == [
        third,
        first,
    ]
    assert [row.id for row in await store.list_for_user(user, None, None, limit=1)] == [
        third
    ]


async def test_delete_removes_the_conversation_its_messages_and_events(db, store, user):
    cid = await store.create(user, "plant_db", QUESTION)
    await store.append_message(cid, "user", QUESTION)
    await store.add_event(cid, 1, "turn.started", {"turn": 1, "question": QUESTION})

    await store.delete(cid)

    assert await store.get(cid) is None
    assert await count(db, Message) == 0
    assert await count(db, AgentStep) == 0


async def test_results_for_maps_this_conversations_result_ids_to_column_names(
    db, store, user
):
    cid = await store.create(user, "plant_db", QUESTION)
    other = await store.create(user, "plant_db", "Another question")
    result_id = uuid.uuid4()

    def run(conversation_id, status, result_id=None, columns=None) -> QueryRun:
        return QueryRun(
            conversation_id=conversation_id,
            user_id=user,
            connection_id="plant_db",
            sql="SELECT 1",
            sql_hash="h",
            status=status,
            result_id=result_id,
            result_columns=columns,
        )

    db.add_all(
        [
            run(
                cid, "ok", result_id, [{"name": "prod_date"}, {"name": "actual_tonnes"}]
            ),
            run(cid, "rejected"),
            run(other, "ok", uuid.uuid4(), [{"name": "mill_code"}]),
        ]
    )
    await db.commit()

    assert await store.results_for(cid) == {
        str(result_id): ["prod_date", "actual_tonnes"]
    }
