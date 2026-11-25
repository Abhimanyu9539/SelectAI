"""Admins edit the business terms, and a change reaches the agent's catalog and prompt on the next question."""

import json
import uuid

import pytest
from sqlalchemy import func, select

from selectai.agent.prompts import build_system
from selectai.agent.tools import ToolContext, execute_tool
from selectai.appdb.models import GlossaryTerm
from selectai.appdb.session import session_factory
from selectai.catalog.catalog import Catalog, load_catalog, render_glossary_text
from selectai.catalog.glossary import seed_glossary
from selectai.connections.registry import AccessPolicy
from selectai.query.service import QueryContext
from tests.fixtures.api import ADMIN, STAFF, login

pytestmark = pytest.mark.integration

OPEN = AccessPolicy(None, frozenset(), 5_000_000)
EXISTS = {"detail": "That meaning already exists for this term."}
NOT_FOUND = {"detail": "Meaning not found."}


def meaning(**fields) -> dict:
    return {
        "connection_id": "plant_db",
        "term": "output",
        "meaning_label": "Planned tonnes",
        "detail": "production_plan.planned_tonnes",
        "tables": ["production_plan"],
        "columns": ["production_plan.planned_tonnes"],
        "sql_snippet": "SUM(planned_tonnes)",
        **fields,
    }


@pytest.fixture
async def http(api, db, setup):
    """The admin's client, with the terms of glossary.yaml seeded: "scrap" (2 meanings) and "output" (1) on plant_db."""
    await seed_glossary(db)
    client = await api()
    await login(client, ADMIN)
    return client


async def catalog(db, policy=OPEN) -> Catalog:
    async with session_factory(db.bind)() as session:  # a new session, so nothing is read from an earlier load
        return await load_catalog(session, "plant_db", policy)


def labels(cat: Catalog, term: str) -> list[str]:
    return [m.label for e in cat.glossary if e.term == term for m in e.meanings]


async def terms(http) -> dict[str, list[dict]]:
    r = await http.get("/glossary", params={"connection_id": "plant_db"})
    assert r.status_code == 200, r.text
    return {t["term"]: t["meanings"] for t in r.json()}


async def test_a_new_meaning_reaches_the_catalog_and_the_prompt(http, db):
    r = await http.post("/glossary", json=meaning(term="  Output "))

    assert r.status_code == 201
    cat = await catalog(db)
    assert labels(cat, "output") == ["Actual tonnes produced", "Planned tonnes"]
    assert (
        '- "output": 1) Actual tonnes produced (daily_production, production_plan); 2) Planned tonnes (production_plan)'
        in build_system(cat)[2]["text"].splitlines()
    )


async def test_the_agent_reads_the_sql_snippet(http, db):
    await http.post("/glossary", json=meaning())
    cat = await catalog(db)
    query = QueryContext(uuid.uuid4(), "admin", cat.connection, cat, OPEN, conversation_id=None)

    out = await execute_tool("search_schema", {"terms": ["output"]}, ToolContext(query, service=None))

    [entry] = json.loads(out.content)["glossary"]
    assert [(m["label"], m["sql_snippet"]) for m in entry["meanings"]] == [
        ("Actual tonnes produced", None),
        ("Planned tonnes", "SUM(planned_tonnes)"),
    ]


async def test_a_snippet_in_the_glossary_file_is_seeded(http, db, tmp_path):
    file = tmp_path / "glossary.yaml"
    entry = {"label": "All mills", "detail": "", "tables": ["mills"], "columns": [], "sql_snippet": "COUNT(*)"}
    file.write_text(json.dumps({"plant_db": [{"term": "mills", "meanings": [entry]}]}))  # JSON is valid YAML

    await seed_glossary(db, file)

    assert [m["sql_snippet"] for m in (await terms(http))["mills"]] == ["COUNT(*)"]


async def test_the_list_is_sorted_by_term_and_then_id(http):
    created = (await http.post("/glossary", json=meaning())).json()

    r = await http.get("/glossary", params={"connection_id": "plant_db"})

    assert [t["term"] for t in r.json()] == ["output", "scrap"]
    seeded, added = r.json()[0]["meanings"]
    assert seeded["label"] == "Actual tonnes produced"
    assert added == created
    assert added == {
        "id": created["id"],
        "label": "Planned tonnes",
        "detail": "production_plan.planned_tonnes",
        "tables": ["production_plan"],
        "columns": ["production_plan.planned_tonnes"],
        "sql_snippet": "SUM(planned_tonnes)",
    }


async def test_a_changed_meaning_keeps_its_place(http, db):
    first, second = (await terms(http))["scrap"]
    before = render_glossary_text(await catalog(db))
    body = meaning(
        term="scrap",
        meaning_label="Scrap tonnes",
        detail="New detail",
        tables=["coil_scrap"],
        columns=["coil_scrap.scrap_weight_t"],
        sql_snippet=None,
    )

    r = await http.put(f"/glossary/{first['id']}", json=body)

    assert r.status_code == 200
    changed = {
        "id": first["id"],
        "label": "Scrap tonnes",
        "detail": "New detail",
        "tables": ["coil_scrap"],
        "columns": ["coil_scrap.scrap_weight_t"],
        "sql_snippet": None,
    }
    assert r.json() == changed
    assert (await terms(http))["scrap"] == [changed, second]
    after = render_glossary_text(await catalog(db))
    assert after == before.replace("Coil scrap by weight", "Scrap tonnes")
    assert render_glossary_text(await catalog(db)) == after


async def test_a_repeated_meaning_gives_409(http, db):
    # The same term and label on another database isn't a repeat.
    db.add(
        GlossaryTerm(
            connection_id="quality_db", term="output", meaning_label="Planned tonnes", detail="", tables=[], columns=[]
        )
    )
    await db.commit()
    created = await http.post("/glossary", json=meaning())
    scrap = (await terms(http))["scrap"][0]

    again = await http.post("/glossary", json=meaning(term="OUTPUT", meaning_label=" Planned tonnes "))
    onto_another = await http.put(f"/glossary/{scrap['id']}", json=meaning())
    onto_itself = await http.put(f"/glossary/{created.json()['id']}", json=meaning(detail="Better words"))

    assert created.status_code == 201
    assert (again.status_code, again.json()) == (409, EXISTS)
    assert (onto_another.status_code, onto_another.json()) == (409, EXISTS)
    assert (onto_itself.status_code, onto_itself.json()["detail"]) == (200, "Better words")
    assert len((await terms(http))["output"]) == 2


async def test_unknown_names_give_422_naming_them(http):
    before = await terms(http)
    body = meaning(tables=["production_plan", "coilz"], columns=["coils.wieght_t"])

    created = await http.post("/glossary", json=body)
    changed = await http.put(f"/glossary/{before['output'][0]['id']}", json=body)

    for r in (created, changed):
        assert (r.status_code, r.json()) == (422, {"detail": "Not in this database: coilz, coils.wieght_t"})
    assert await terms(http) == before


@pytest.mark.parametrize("fields", [{"term": "  "}, {"meaning_label": " "}, {"tables": []}])
async def test_a_meaning_needs_a_term_a_label_and_a_table(http, fields):
    r = await http.post("/glossary", json=meaning(**fields))

    assert r.status_code == 422


async def test_a_deleted_meaning_leaves_the_catalog(http, db):
    ids = {term: [m["id"] for m in meanings] for term, meanings in (await terms(http)).items()}

    r = await http.delete(f"/glossary/{ids['scrap'][0]}")
    last = await http.delete(f"/glossary/{ids['output'][0]}")

    assert (r.status_code, last.status_code) == (204, 204)
    cat = await catalog(db)
    assert [(e.term, [m.label for m in e.meanings]) for e in cat.glossary] == [("scrap", ["Rejected slabs by count"])]


async def test_an_unknown_meaning_gives_404(http):
    changed = await http.put("/glossary/999", json=meaning())
    deleted = await http.delete("/glossary/999")

    assert (changed.status_code, changed.json()) == (404, NOT_FOUND)
    assert (deleted.status_code, deleted.json()) == (404, NOT_FOUND)


async def test_a_column_of_a_hidden_table_hides_the_meaning(http, db):
    """An admin can name a column whose table isn't in the meaning's tables. Its name must not reach staff either."""
    await http.post("/glossary", json=meaning(columns=["daily_production.actual_tonnes"]))

    plan_only = await catalog(db, AccessPolicy(frozenset({"production_plan"}), frozenset(), 5_000_000))
    both = await catalog(db, AccessPolicy(frozenset({"production_plan", "daily_production"}), frozenset(), 5_000_000))

    assert labels(plan_only, "output") == []
    assert labels(both, "output") == ["Actual tonnes produced", "Planned tonnes"]


async def test_only_admins_reach_the_glossary(http, db):
    id = (await terms(http))["scrap"][0]["id"]

    async def responses() -> list[tuple[int, dict]]:
        answers = [
            await http.get("/glossary", params={"connection_id": "plant_db"}),
            await http.post("/glossary", json=meaning()),
            await http.put(f"/glossary/{id}", json=meaning()),
            await http.delete(f"/glossary/{id}"),
        ]
        return [(r.status_code, r.json()) for r in answers]

    await login(http, STAFF)
    as_staff = await responses()
    http.cookies.clear()
    signed_out = await responses()

    assert as_staff == [(403, {"detail": "Only admins can do this."})] * 4
    assert [status for status, _ in signed_out] == [401] * 4
    assert await db.scalar(select(func.count()).select_from(GlossaryTerm)) == 5  # as seeded: 3 here, 2 on quality_db
