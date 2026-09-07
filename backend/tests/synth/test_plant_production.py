from collections import Counter
from datetime import datetime, timedelta

from conftest import END, read_csv
from selectai.synth.plant import planted_dip_day

DIP = planted_dip_day(END)


def last_days(n):
    """ISO dates of the last n days, END included."""
    return {(END - timedelta(days=i)).isoformat() for i in range(n)}


def plant_rows(small_build, table):
    out_dir, _ = small_build
    return read_csv(out_dir / "plant_db" / f"{table}.csv")


def downtime_minutes(rows, key, days):
    """Sum duration_min by key(row) over stoppages that start in days."""
    totals = Counter()
    for r in rows:
        if r["start_time"][:10] in days:
            totals[key(r)] += int(r["duration_min"])
    return totals


def test_plan_and_actual_cover_every_mill_shift_day(small_build):
    for table, day_col in (("production_plan", "plan_date"), ("daily_production", "prod_date")):
        rows = plant_rows(small_build, table)
        assert len(rows) == 4 * 3 * 120
        assert len({(r[day_col], r["mill_id"], r["shift_id"]) for r in rows}) == 4 * 3 * 120


def test_mill3_most_downtime_last_7_days(small_build):
    totals = downtime_minutes(plant_rows(small_build, "downtime_events"), lambda r: r["mill_id"], last_days(7))
    (top_mill, first), (_, second) = totals.most_common(2)
    assert top_mill == "3" and first >= 1.5 * second


def test_mill3_top_reason_roll_change(small_build):
    mill3 = [r for r in plant_rows(small_build, "downtime_events") if r["mill_id"] == "3"]
    totals = downtime_minutes(mill3, lambda r: r["reason"], last_days(7))
    assert totals.most_common(1)[0][0] == "roll change"


def test_dip_day_is_lowest_of_last_14(small_build):
    days = last_days(14)
    totals = Counter()
    for r in plant_rows(small_build, "daily_production"):
        if r["prod_date"] in days:
            totals[r["prod_date"]] += float(r["actual_tonnes"])
    (first_day, first), (_, second) = sorted(totals.items(), key=lambda kv: kv[1])[:2]
    assert first_day == DIP.isoformat() and second >= first * 1.15


def test_long_roll_change_on_dip_day(small_build):
    assert any(
        r["mill_id"] == "3" and r["reason"] == "roll change"
        and r["start_time"][:10] == DIP.isoformat() and r["duration_min"] == "360"
        for r in plant_rows(small_build, "downtime_events")
    )


def test_downtime_durations_consistent(small_build):
    fmt = "%Y-%m-%d %H:%M:%S"
    for r in plant_rows(small_build, "downtime_events"):
        length = datetime.strptime(r["end_time"], fmt) - datetime.strptime(r["start_time"], fmt)
        assert length == timedelta(minutes=int(r["duration_min"]))
