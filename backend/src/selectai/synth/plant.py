"""PLANT_DB data: reference tables, production, downtime, coils and their events, scrap and slab rejections.

The planted stories (facts the tests and the evals rely on):
1. Over the last 7 days Mill 3 has the most downtime, at least 1.5x the next mill, mostly roll changes.
2. On the dip day Mill 3 has a single 360-minute roll change from 06:30 and makes 20% of plan in every shift,
   so the plant's output that day is the lowest of the last 14 days by at least 15%.
"""
from datetime import date, datetime, time, timedelta
from pathlib import Path

from selectai.synth.csv_out import csv_table
from selectai.synth.profiles import Profile, table_rng

MILLS = [
    (1, "M1", "Mill 1", "hot strip", 2400.0),
    (2, "M2", "Mill 2", "hot strip", 2200.0),
    (3, "M3", "Mill 3", "hot strip", 2600.0),
    (4, "M4", "Mill 4", "cold rolling", 2000.0),
]

SHIFTS = [
    (1, "A", "Shift A", time(6), time(14)),
    (2, "B", "Shift B", time(14), time(22)),
    (3, "C", "Shift C", time(22), time(6)),
]

STEEL_GRADES = [
    (1, "S235JR", "structural", 235),
    (2, "S275JR", "structural", 275),
    (3, "S355J2", "structural", 355),
    (4, "DC01", "cold forming", 140),
    (5, "DC04", "cold forming", 140),
    (6, "DX51D", "galvanizing", 140),
    (7, "API5L-X52", "line pipe", 360),
    (8, "API5L-X65", "line pipe", 450),
]

DOWNTIME_REASONS = [
    "roll change", "electrical fault", "mechanical fault",
    "planned maintenance", "waiting for material", "quality hold",
]

SHIFT_MINUTES = 480
STORY_MILL = 3
SHIFT_A, SHIFT_B = 1, 2
# In the last 14 days each mill has at most one random stoppage a day (0-3 before that),
# so the planted stories stand out from the random noise.
QUIET_DAYS = 14
DIP_OUTPUT = 0.2  # share of plan Mill 3 makes in each shift of the dip day

SCRAP_SHARE = 0.02
DISPATCH_SHARE = 0.6  # coils dispatched 5-8.5 days after rolling; the rest stay in stock
SCRAP_REASONS = [
    "surface defect", "edge crack", "out of dimension tolerance",
    "coil collapse", "handling damage", "mechanical properties out of spec",
]
SLAB_REASONS = ["surface cracks", "corner cracks", "wrong dimensions", "chemistry out of spec", "inclusions", "too cold to roll"]
YARDS = ["Coil yard A", "Coil yard B", "Coil yard C"]


def planted_dip_day(end_date: date) -> date:
    return end_date - timedelta(days=4)


def write_production(plant_dir: Path, profile: Profile, end_date: date, seed: int) -> dict[str, int]:
    """Write every generated PLANT_DB table (all but mills, shifts and steel_grades); return their row counts."""
    days = [end_date - timedelta(days=profile.days - 1 - i) for i in range(profile.days)]
    plan = _plan(days, seed)
    stops = _stoppages(days, end_date, seed)
    actual = _actual(plan, stops, end_date, seed)
    counts = {
        "plant_db.production_plan": _write_plan(plant_dir, plan),
        "plant_db.daily_production": _write_actual(plant_dir, plan, stops, actual, profile),
        "plant_db.downtime_events": _write_downtime(plant_dir, stops),
    }
    counts.update(_write_coils(plant_dir, plan, actual, profile, end_date, seed))
    counts["plant_db.slab_rejections"] = _write_slab_rejections(plant_dir, days, seed)
    return counts


def _plan(days: list[date], seed: int) -> dict[tuple, tuple]:
    """(day, mill_id, shift_id) -> (grade_id, planned_tonnes)."""
    rng = table_rng(seed, "production_plan")
    grade_ids = [g[0] for g in STEEL_GRADES]
    plan = {}
    for day in days:
        for mill_id, *_, capacity in MILLS:
            for shift_id, *_ in SHIFTS:
                plan[day, mill_id, shift_id] = (rng.choice(grade_ids), round(capacity / 3 * rng.uniform(0.92, 1.00), 1))
    return plan


def _stoppages(days: list[date], end_date: date, seed: int) -> dict[tuple, dict]:
    """(day, mill_id) -> {shift_id: (start_offset_min, minutes, reason, note)}; at most one stoppage per shift."""
    rng = table_rng(seed, "downtime_events")
    quiet_from = end_date - timedelta(days=QUIET_DAYS - 1)
    stops = {}
    for day in days:
        most = 1 if day >= quiet_from else 3
        for mill_id, *_ in MILLS:
            shifts = rng.sample([s[0] for s in SHIFTS], rng.randint(0, most))
            stops[day, mill_id] = {shift_id: _random_stop(rng) for shift_id in shifts}

    # Story 1: one extra roll change for Mill 3 on each of the last 7 days, in shift A or B
    # so it starts on that calendar day. The dip day gets the long one below instead.
    dip = planted_dip_day(end_date)
    for back in range(7):
        day = end_date - timedelta(days=back)
        if day != dip:
            day_stops = stops[day, STORY_MILL]
            shift_id = rng.choice([s for s in (SHIFT_A, SHIFT_B) if s not in day_stops])
            minutes = rng.randint(90, 150)
            day_stops[shift_id] = (rng.randint(0, SHIFT_MINUTES - minutes), minutes, "roll change", None)

    # Story 2: Mill 3's only stoppage on the dip day is a 360-minute roll change from 06:30 in shift A.
    note = "Roll change overran; mill ran at reduced speed for the rest of the day."
    stops[dip, STORY_MILL] = {SHIFT_A: (30, 360, "roll change", note)}
    return stops


def _random_stop(rng) -> tuple:
    minutes = rng.randint(15, 120)
    return (rng.randint(0, SHIFT_MINUTES - minutes), minutes, rng.choice(DOWNTIME_REASONS), None)


def _write_plan(plant_dir: Path, plan: dict) -> int:
    columns = ["plan_id", "plan_date", "mill_id", "shift_id", "grade_id", "planned_tonnes"]
    with csv_table(plant_dir, "production_plan", columns) as w:
        for plan_id, ((day, mill_id, shift_id), (grade_id, planned)) in enumerate(plan.items(), start=1):
            w.row(plan_id, day, mill_id, shift_id, grade_id, planned)
    return w.count


def _stop_minutes(stops: dict, day: date, mill_id: int, shift_id: int) -> int:
    stop = stops[day, mill_id].get(shift_id)
    return stop[1] if stop else 0


def _actual(plan: dict, stops: dict, end_date: date, seed: int) -> dict[tuple, float]:
    """(day, mill_id, shift_id) -> actual tonnes = plan x (1 - downtime minutes in the shift / 480) x U(0.95, 1.03)."""
    rng = table_rng(seed, "daily_production")
    dip = planted_dip_day(end_date)
    actual = {}
    for (day, mill_id, shift_id), (_, planned) in plan.items():
        tonnes = planned * (1 - _stop_minutes(stops, day, mill_id, shift_id) / SHIFT_MINUTES) * rng.uniform(0.95, 1.03)
        if day == dip and mill_id == STORY_MILL:
            tonnes = planned * DIP_OUTPUT  # story 2
        actual[day, mill_id, shift_id] = round(tonnes, 1)
    return actual


def _write_actual(plant_dir: Path, plan: dict, stops: dict, actual: dict, profile: Profile) -> int:
    """Run hours and coils produced follow from the shift's downtime and actual tonnes."""
    columns = ["production_id", "prod_date", "mill_id", "shift_id", "grade_id", "actual_tonnes", "coils_produced", "run_hours"]
    with csv_table(plant_dir, "daily_production", columns) as w:
        for production_id, ((day, mill_id, shift_id), (grade_id, planned)) in enumerate(plan.items(), start=1):
            tonnes = actual[day, mill_id, shift_id]
            coils = round(profile.coils_per_mill_shift_day * tonnes / planned)
            run_hours = round((SHIFT_MINUTES - _stop_minutes(stops, day, mill_id, shift_id)) / 60, 1)
            w.row(production_id, day, mill_id, shift_id, grade_id, tonnes, coils, run_hours)
    return w.count


def _write_downtime(plant_dir: Path, stops: dict) -> int:
    shift_start = {shift_id: start for shift_id, _, _, start, _ in SHIFTS}
    rows = []
    for (day, mill_id), day_stops in stops.items():
        for shift_id, (offset, minutes, reason, note) in day_stops.items():
            start = datetime.combine(day, shift_start[shift_id]) + timedelta(minutes=offset)
            rows.append((start, mill_id, shift_id, minutes, reason, note))
    rows.sort(key=lambda r: (r[0], r[1]))  # by start time, then mill

    columns = ["downtime_id", "mill_id", "shift_id", "start_time", "end_time", "duration_min", "reason", "is_planned", "notes"]
    with csv_table(plant_dir, "downtime_events", columns) as w:
        for downtime_id, (start, mill_id, shift_id, minutes, reason, note) in enumerate(rows, start=1):
            end = start + timedelta(minutes=minutes)
            w.row(downtime_id, mill_id, shift_id, start, end, minutes, reason, reason == "planned maintenance", note)
    return w.count


def _write_coils(plant_dir: Path, plan: dict, actual: dict, profile: Profile, end_date: date, seed: int) -> dict[str, int]:
    """Write coils, coil_events and coil_scrap together. Events go straight to the file: the large profile has about 20 M.

    Each shift's coils share its actual tonnes, so coil weights add up to daily_production.
    """
    rng = table_rng(seed, "coils")
    event_rng = table_rng(seed, "coil_events")
    scrap_rng = table_rng(seed, "coil_scrap")
    last_shift_end = datetime.combine(end_date + timedelta(days=1), time(6))  # no event is later than this
    hot = {mill_id: mill_type == "hot strip" for mill_id, _, _, mill_type, _ in MILLS}
    shift_code = {shift_id: (code, start) for shift_id, code, _, start, _ in SHIFTS}
    per_shift = profile.coils_per_mill_shift_day

    coil_columns = ["coil_id", "coil_number", "mill_id", "shift_id", "grade_id", "prod_date",
                    "weight_t", "thickness_mm", "width_mm", "status"]
    event_columns = ["event_id", "coil_id", "event_time", "event_type", "location", "temperature_c"]
    scrap_columns = ["scrap_id", "coil_id", "mill_id", "scrap_date", "scrap_weight_t", "reason"]
    with (
        csv_table(plant_dir, "coils", coil_columns) as coils,
        csv_table(plant_dir, "coil_events", event_columns) as events,
        csv_table(plant_dir, "coil_scrap", scrap_columns) as scrap,
    ):
        for (day, mill_id, shift_id), (grade_id, _) in plan.items():
            code, start = shift_code[shift_id]
            for seq in range(1, per_shift + 1):
                coil_id = coils.count + 1
                # Coils are rolled one after another through the shift.
                rolled = datetime.combine(day, start) + timedelta(minutes=(seq - 1 + rng.random()) * SHIFT_MINUTES / per_shift)
                weight = round(actual[day, mill_id, shift_id] / per_shift * rng.uniform(0.9, 1.1), 2)
                thickness = round(rng.uniform(1.8, 12.0) if hot[mill_id] else rng.uniform(0.4, 2.5), 2)
                width = rng.randrange(900, 1851, 50)
                draw = rng.random()
                dispatch_after = timedelta(days=rng.uniform(5, 8.5))
                if draw < SCRAP_SHARE:
                    status = "scrapped"
                elif draw < SCRAP_SHARE + DISPATCH_SHARE and rolled + dispatch_after <= last_shift_end:
                    status = "dispatched"
                else:
                    status = "in stock"
                coils.row(coil_id, f"C{day:%y%m%d}M{mill_id}{code}{seq:03d}", mill_id, shift_id, grade_id, day,
                          weight, thickness, width, status)

                timeline = _coil_timeline(event_rng, mill_id, hot[mill_id], status, dispatch_after, profile.events_per_coil)
                # Coils rolled in the last few days have their timeline squeezed so it ends by the last shift's end.
                squeeze = min(1.0, (last_shift_end - rolled) / timeline[-1][0])
                for after, event_type, location, temperature in timeline:
                    events.row(events.count + 1, coil_id, rolled + after * squeeze, event_type, location, temperature)

                if status == "scrapped":
                    scrap_date = min((rolled + timeline[-1][0] * squeeze).date(), end_date)
                    scrap.row(scrap.count + 1, coil_id, mill_id, scrap_date, weight, scrap_rng.choice(SCRAP_REASONS))
    return {"plant_db.coils": coils.count, "plant_db.coil_events": events.count, "plant_db.coil_scrap": scrap.count}


def _coil_timeline(rng, mill_id: int, hot: bool, status: str, dispatch_after: timedelta, count: int) -> list[tuple]:
    """A coil's `count` events in life order, as (time after rolling, event_type, location, temperature_c).

    rolled, coiled, temperature readings (count - 7 of them, cooling), weighed, inspected, moved, packed,
    then dispatched or a last move (to the scrap bay for scrapped coils).
    """
    minutes = 0.0
    timeline = [(0.0, "rolled", f"Mill {mill_id} rolling stand", None)]
    minutes += rng.uniform(2, 4)
    timeline.append((minutes, "coiled", f"Mill {mill_id} coiler", None))
    temperature = rng.uniform(560, 680) if hot else rng.uniform(60, 140)
    for _ in range(count - 7):
        minutes += rng.uniform(0.5, 1.5)
        timeline.append((minutes, "temperature reading", f"Mill {mill_id} cooling bay", round(temperature, 1)))
        temperature = max(30.0, temperature - rng.uniform(0.3, 1.2))
    for event_type, location, low, high in (
        ("weighed", f"Mill {mill_id} weigh station", 10, 30),
        ("inspected", "Inspection line", 60, 480),
        ("moved", rng.choice(YARDS), 60, 1440),
        ("packed", "Packing line", 1440, 4320),
    ):
        minutes += rng.uniform(low, high)
        timeline.append((minutes, event_type, location, None))
    if status == "dispatched":
        timeline.append((dispatch_after / timedelta(minutes=1), "dispatched", "Shipping bay", None))
    else:
        minutes += rng.uniform(720, 5040)
        timeline.append((minutes, "moved", "Scrap bay" if status == "scrapped" else rng.choice(YARDS), None))
    return [(timedelta(minutes=m), event_type, location, temp) for m, event_type, location, temp in timeline]


def _write_slab_rejections(plant_dir: Path, days: list[date], seed: int) -> int:
    """1-4 slabs rejected a day at the hot strip mills, so every day has some."""
    rng = table_rng(seed, "slab_rejections")
    hot_mills = [mill_id for mill_id, _, _, mill_type, _ in MILLS if mill_type == "hot strip"]
    grade_ids = [g[0] for g in STEEL_GRADES]
    columns = ["rejection_id", "slab_number", "mill_id", "grade_id", "reject_date", "reason", "slab_weight_t"]
    with csv_table(plant_dir, "slab_rejections", columns) as w:
        for day in days:
            for seq in range(1, rng.randint(1, 4) + 1):
                w.row(w.count + 1, f"S{day:%y%m%d}-{seq:02d}", rng.choice(hot_mills), rng.choice(grade_ids), day,
                      rng.choice(SLAB_REASONS), round(rng.uniform(18, 32), 2))
    return w.count
