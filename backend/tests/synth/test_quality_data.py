from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

import pytest

from conftest import END, read_csv
from selectai.synth.plant import STEEL_GRADES

TABLES = ("customers", "customer_orders", "dispatches", "inspections", "lab_tests", "test_results", "defects", "complaints")


@pytest.fixture(scope="module")
def quality(small_build):
    out_dir, _ = small_build
    return {t: read_csv(out_dir / "quality_db" / f"{t}.csv") for t in TABLES}


@pytest.fixture(scope="module")
def coils(small_build):
    out_dir, _ = small_build
    return read_csv(out_dir / "plant_db" / "coils.csv")


def test_all_quality_csvs_exist(small_build):
    out_dir, _ = small_build
    assert sorted(p.stem for p in (out_dir / "quality_db").glob("*.csv")) == sorted(TABLES)


def test_each_dispatched_coil_dispatched_once(quality, coils):
    dispatched = sorted(c["coil_number"] for c in coils if c["status"] == "dispatched")
    assert dispatched
    assert sorted(d["coil_number"] for d in quality["dispatches"]) == dispatched


def test_one_inspection_per_coil_with_its_mill(quality, coils):
    mill_of = {c["coil_number"]: f"M{c['mill_id']}" for c in coils}
    inspections = quality["inspections"]
    assert sorted(i["coil_number"] for i in inspections) == sorted(mill_of)
    assert all(i["mill_code"] == mill_of[i["coil_number"]] for i in inspections)


def test_defects_only_on_hold_or_reject(quality):
    flagged = {i["inspection_id"] for i in quality["inspections"] if i["result"] in ("hold", "reject")}
    per_inspection = Counter(d["inspection_id"] for d in quality["defects"])
    assert flagged
    assert set(per_inspection) == flagged
    assert all(1 <= n <= 3 for n in per_inspection.values())


def test_within_spec_matches_limits(quality):
    for r in quality["test_results"]:
        value = Decimal(r["value"])
        low = Decimal(r["spec_min"]) if r["spec_min"] else Decimal("-Infinity")
        high = Decimal(r["spec_max"]) if r["spec_max"] else Decimal("Infinity")
        assert r["within_spec"] == ("1" if low <= value <= high else "0")


def test_complaints_reference_customers_and_orders(quality):
    customer_ids = {c["customer_id"] for c in quality["customers"]}
    order_ids = {o["order_id"] for o in quality["customer_orders"]}
    assert quality["complaints"]
    for k in quality["complaints"]:
        assert k["customer_id"] in customer_ids
        assert k["order_id"] == "" or k["order_id"] in order_ids


def test_about_one_coil_in_ten_lab_tested(quality, coils):
    tests = quality["lab_tests"]
    assert 0.05 <= len({t["coil_number"] for t in tests}) / len(coils) <= 0.15
    per_test = Counter(r["test_id"] for r in quality["test_results"])
    assert set(per_test) == {t["test_id"] for t in tests}
    assert all(3 <= n <= 5 for n in per_test.values())


def test_dates_match_coil_events(quality, small_build):
    """Inspection and dispatch days are the days of the coil's events in PLANT_DB (capped at the last day)."""
    out_dir, _ = small_build
    number = {c["coil_id"]: c["coil_number"] for c in read_csv(out_dir / "plant_db" / "coils.csv")}
    event_day = {}
    for e in read_csv(out_dir / "plant_db" / "coil_events.csv"):
        if e["event_type"] in ("inspected", "dispatched"):
            day = min(date.fromisoformat(e["event_time"][:10]), END)
            event_day[number[e["coil_id"]], e["event_type"]] = day.isoformat()
    assert all(i["inspection_date"] == event_day[i["coil_number"], "inspected"] for i in quality["inspections"])
    assert all(d["dispatch_date"] == event_day[d["coil_number"], "dispatched"] for d in quality["dispatches"])


def test_dispatches_ship_against_orders_of_the_coil_grade(quality, coils):
    grade_code = {str(g[0]): g[1] for g in STEEL_GRADES}
    coil = {c["coil_number"]: c for c in coils}
    orders = {o["order_id"]: o for o in quality["customer_orders"]}
    for d in quality["dispatches"]:
        order, shipped = orders[d["order_id"]], coil[d["coil_number"]]
        assert order["grade_code"] == grade_code[shipped["grade_id"]]
        assert order["order_date"] <= d["dispatch_date"]
        assert float(d["tonnes"]) == float(shipped["weight_t"])


def test_starter_eval_questions_have_data(quality):
    """Task 45's QUALITY_DB reference queries each return rows; {today} is the day after the last day."""
    today = END + timedelta(days=1)

    def last(rows, column, days):
        return [r for r in rows if (today - timedelta(days=days)).isoformat() <= r[column] < today.isoformat()]

    assert last([i for i in quality["inspections"] if i["result"] == "reject"], "inspection_date", 30)
    assert last(quality["complaints"], "complaint_date", 90)
    out_of_spec = {r["test_id"] for r in quality["test_results"] if r["within_spec"] == "0"}
    assert last([t for t in quality["lab_tests"] if t["test_id"] in out_of_spec], "sample_date", 30)
    dispatch_days = {d["dispatch_date"] for d in last(quality["dispatches"], "dispatch_date", 14)}
    assert dispatch_days == {(today - timedelta(days=n)).isoformat() for n in range(1, 15)}
