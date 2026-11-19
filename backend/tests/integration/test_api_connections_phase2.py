"""Admins connect a database with a read-only login, rename it, turn it off and re-read its schema; staff can't."""

from datetime import datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from selectai.appdb.models import SchemaTable
from selectai.config import get_settings
from selectai.connections.registry import get_target_url
from tests.fixtures.api import ADMIN, STAFF, login

pytestmark = pytest.mark.integration

CAN_CHANGE_DATA = {"detail": "This login can change data. Connect with a read-only login."}
TURNED_OFF = {"detail": "This database is turned off."}
UNKNOWN = {"detail": "That database isn't available."}
ONLY_ADMINS = {"detail": "Only admins can do this."}


def new_connection(name="Quality copy", url_field="quality_db_ro_url") -> dict:
    return {"name": name, "engine": "postgresql", "url": getattr(get_settings(), url_field)}


async def as_admin(api):
    http = await api()
    await login(http, ADMIN)
    return http


async def ids(http) -> list[str]:
    return [c["id"] for c in (await http.get("/connections")).json()]


@pytest.mark.parametrize("url_field", ["quality_db_admin_url", "plant_db_admin_url"])
async def test_a_login_that_can_change_data_is_refused(api, setup, url_field):
    http = await as_admin(api)

    r = await http.post("/connections", json=new_connection(url_field=url_field))

    assert (r.status_code, r.json()) == (422, CAN_CHANGE_DATA)
    assert await ids(http) == ["plant_db", "quality_db"]


async def test_a_read_only_login_connects_for_admins_only(api, setup):
    http = await as_admin(api)

    r = await http.post("/connections", json=new_connection())
    admin_sees = await ids(http)
    access = (await http.get("/access", params={"connection_id": "quality_copy"})).json()
    await login(http, STAFF)
    staff_sees = await ids(http)

    assert (r.status_code, r.json()) == (201, {"id": "quality_copy", "table_count": 8})
    assert admin_sees == ["plant_db", "quality_copy", "quality_db"]
    assert staff_sees == ["plant_db", "quality_db"]
    assert [(a["role"], a["allowed_tables"], a["scan_limit"]) for a in access] == [
        ("admin", None, get_settings().default_scan_limit)
    ]


async def test_a_taken_id_gets_a_number(api, setup):
    http = await as_admin(api)

    first = await http.post("/connections", json=new_connection())
    second = await http.post("/connections", json=new_connection())

    assert (first.json()["id"], second.json()["id"]) == ("quality_copy", "quality_copy_2")


async def test_only_admins_see_when_each_database_was_last_read(api, db, setup):
    synced = await db.scalar(select(func.max(SchemaTable.synced_at)).where(SchemaTable.connection_id == "plant_db"))
    http = await as_admin(api)

    admin_sees = {c["id"]: c for c in (await http.get("/connections")).json()}
    await login(http, STAFF)
    staff_sees = (await http.get("/connections")).json()

    assert datetime.fromisoformat(admin_sees["plant_db"]["last_synced_at"]) == synced
    assert admin_sees["quality_db"]["last_synced_at"] is None  # setup syncs PLANT_DB only
    assert admin_sees["plant_db"]["rows_per_second"] is None  # no query has run yet
    assert [("last_synced_at" in c, "rows_per_second" in c) for c in staff_sees] == [(False, False)] * 2


async def test_a_wrong_password_says_why_without_the_url(api, setup):
    url = make_url(get_settings().quality_db_ro_url).set(password="not-the-password")
    http = await as_admin(api)

    r = await http.post(
        "/connections",
        json={"name": "Quality copy", "engine": "postgresql", "url": url.render_as_string(hide_password=False)},
    )

    assert r.status_code == 422
    assert r.json()["detail"].startswith("Couldn't connect")
    assert "://" not in r.json()["detail"]
    assert await ids(http) == ["plant_db", "quality_db"]


async def test_a_turned_off_database_is_hidden_from_staff_and_closed(api, setup):
    http = await as_admin(api)

    r = await http.patch("/connections/quality_db", json={"status": "disabled"})
    admin_sees = await ids(http)
    await login(http, STAFF)
    staff_sees = await ids(http)
    started = await http.post("/conversations", json={"question": "How many defects?", "connection_id": "quality_db"})

    assert r.status_code == 200
    assert admin_sees == ["plant_db", "quality_db"]
    assert staff_sees == ["plant_db"]
    assert (started.status_code, started.json()) == (409, TURNED_OFF)


async def test_a_rename_and_a_new_read_only_url_are_saved(api, db, setup):
    settings = get_settings()
    http = await as_admin(api)

    r = await http.patch("/connections/plant_db", json={"name": "Plant", "url": settings.quality_db_ro_url})
    names = [c["name"] for c in (await http.get("/connections")).json()]

    assert r.status_code == 200
    assert names == ["Plant", "QUALITY_DB"]
    assert await get_target_url(db, "plant_db", settings.fernet_key.get_secret_value()) == settings.quality_db_ro_url


async def test_a_new_url_that_can_change_data_is_refused(api, db, setup):
    settings = get_settings()
    http = await as_admin(api)

    r = await http.patch("/connections/plant_db", json={"url": settings.plant_db_admin_url})

    assert (r.status_code, r.json()) == (422, CAN_CHANGE_DATA)
    assert await get_target_url(db, "plant_db", settings.fernet_key.get_secret_value()) == settings.plant_db_ro_url


async def test_sync_schema_reads_the_tables_again(api, setup):
    http = await as_admin(api)

    plant = await http.post("/connections/plant_db/sync-schema")
    quality = await http.post("/connections/quality_db/sync-schema")
    counts = {c["id"]: c["table_count"] for c in (await http.get("/connections")).json()}

    assert (plant.status_code, plant.json()) == (200, {"table_count": 10})
    assert quality.json() == {"table_count": 8}
    assert counts == {"plant_db": 10, "quality_db": 8}  # setup syncs PLANT_DB only


async def test_schema_lists_each_table_with_its_columns(api, setup):
    http = await as_admin(api)

    r = await http.get("/connections/plant_db/schema")

    names = [t["name"] for t in r.json()]
    coils = next(t for t in r.json() if t["name"] == "coils")
    assert r.status_code == 200
    assert len(names) == 10 and names == sorted(names)
    assert "weight_t" in coils["columns"]


async def test_an_unknown_connection_gives_404(api, setup):
    http = await as_admin(api)

    for method, path, body in [
        ("PATCH", "/connections/nope", {"status": "disabled"}),
        ("POST", "/connections/nope/sync-schema", None),
        ("GET", "/connections/nope/schema", None),
    ]:
        r = await http.request(method, path, json=body)
        assert (path, r.status_code, r.json()) == (path, 404, UNKNOWN)


async def test_staff_get_403_on_every_admin_endpoint(api, setup):
    http = await api()
    await login(http, STAFF)

    for method, path, body in [
        ("POST", "/connections", new_connection()),
        ("PATCH", "/connections/plant_db", {"status": "disabled"}),
        ("POST", "/connections/plant_db/sync-schema", None),
        ("GET", "/connections/plant_db/schema", None),
    ]:
        r = await http.request(method, path, json=body)
        assert (path, r.status_code, r.json()) == (path, 403, ONLY_ADMINS)
