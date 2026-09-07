import re
from datetime import datetime, time, timedelta

import pytest

from conftest import END, read_csv


@pytest.fixture(scope="module")
def plant(small_build):
    out_dir, _ = small_build
    tables = ("coils", "coil_events", "coil_scrap", "slab_rejections")
    return {t: read_csv(out_dir / "plant_db" / f"{t}.csv") for t in tables}


def test_coil_and_event_counts(plant):
    assert len(plant["coils"]) == 4 * 3 * 120 * 12
    assert len(plant["coil_events"]) == len(plant["coils"]) * 8


def test_events_belong_to_coils_within_10_days(plant):
    prod_dates = {c["coil_id"]: datetime.fromisoformat(c["prod_date"]) for c in plant["coils"]}
    for e in plant["coil_events"]:
        assert e["coil_id"] in prod_dates
        start = prod_dates[e["coil_id"]]
        assert start <= datetime.fromisoformat(e["event_time"]) <= start + timedelta(days=10)


def test_coil_numbers_match_format(plant):
    pattern = re.compile(r"^C\d{6}M[1-4][ABC]\d{3}$")
    assert all(pattern.match(c["coil_number"]) for c in plant["coils"])


def test_coil_scrap_share_and_status(plant):
    assert 0.015 <= len(plant["coil_scrap"]) / len(plant["coils"]) <= 0.025
    scrapped = [c["coil_id"] for c in plant["coils"] if c["status"] == "scrapped"]
    assert sorted(s["coil_id"] for s in plant["coil_scrap"]) == sorted(scrapped)


def test_scrap_and_slab_rejections_in_last_30_days(plant):
    last_30 = {(END - timedelta(days=i)).isoformat() for i in range(30)}
    assert last_30 <= {r["reject_date"] for r in plant["slab_rejections"]}
    assert any(s["scrap_date"] in last_30 for s in plant["coil_scrap"])


def test_older_coils_mostly_dispatched(plant):
    cutoff = (END - timedelta(days=14)).isoformat()
    older = [c for c in plant["coils"] if c["prod_date"] < cutoff]
    share = sum(c["status"] == "dispatched" for c in older) / len(older)
    assert 0.5 <= share <= 0.7


def test_temperature_only_on_temperature_readings(plant):
    for e in plant["coil_events"]:
        assert (e["temperature_c"] != "") == (e["event_type"] == "temperature reading")


def test_no_event_after_the_last_shift(plant):
    last_shift_end = datetime.combine(END + timedelta(days=1), time(6))
    assert max(datetime.fromisoformat(e["event_time"]) for e in plant["coil_events"]) <= last_shift_end
