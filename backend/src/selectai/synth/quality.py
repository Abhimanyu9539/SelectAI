"""QUALITY_DB data: orders, dispatches, inspections, defects, lab tests and complaints.

It reads back the coils and coil events PLANT_DB has just written, so the two databases agree:
- every dispatched coil ships once, against an order for its grade, on the day of its "dispatched" event;
- every coil is inspected once, on the day of its "inspected" event, and the scrapped coils are the rejects.
Date columns are capped at the last day, like coil_scrap.scrap_date: a shift C event can fall after midnight.
"""
import csv
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from selectai.synth.csv_out import csv_table
from selectai.synth.plant import MILLS, STEEL_GRADES
from selectai.synth.profiles import Profile, table_rng

HOLD_SHARE = 0.05  # of the coils that are not scrapped
LAB_TEST_SHARE = 0.1
COMPLAINT_CHANCE = 1 / 3  # about one complaint every 3 days
OPEN_ORDER_DAYS = 7  # orders placed in the last week may have nothing shipped yet
SHIPPED_DAYS = 14  # a fully shipped order is 'shipped' for 14 days after its last dispatch, then 'closed'

CITIES = {
    "Germany": ["Duisburg", "Stuttgart"],
    "Poland": ["Katowice", "Gdansk"],
    "Czech Republic": ["Ostrava", "Brno"],
    "Austria": ["Linz", "Graz"],
    "Italy": ["Milan", "Turin"],
    "France": ["Lyon", "Dunkirk"],
    "Netherlands": ["Rotterdam", "Eindhoven"],
    "Sweden": ["Gothenburg", "Lulea"],
}
INSPECTORS = ["A. Novak", "B. Keller", "C. Rossi", "D. Lindqvist", "E. Dubois", "F. Kowalski"]
DEFECT_TYPES = ["scratch", "edge crack", "scale", "dent", "coating"]
LABS = ["Central lab", "Rolling mill lab"]

# test_type -> (property, spec_min, spec_max, lowest value, highest value). Values are drawn between the
# last two, which reach a little past the spec, so a few results are out of spec.
TEST_PROPERTIES = {
    "tensile": [
        ("yield strength (MPa)", 235, None, 225, 520),
        ("tensile strength (MPa)", 360, 680, 345, 700),
        ("elongation (%)", 18, None, 16, 38),
        ("yield to tensile ratio", None, 0.9, 0.6, 0.92),
        ("reduction of area (%)", 40, None, 38, 70),
    ],
    "hardness": [
        ("hardness (HV10)", 110, 220, 100, 230),
        ("hardness (HRB)", 60, 95, 57, 98),
        ("surface hardness (HV1)", 110, 240, 100, 250),
        ("core hardness (HV10)", 100, 210, 92, 218),
        ("hardness spread (HV10)", None, 25, 2, 27),
    ],
    "chemistry": [
        ("carbon (%)", None, 0.22, 0.03, 0.23),
        ("manganese (%)", 0.3, 1.6, 0.25, 1.65),
        ("silicon (%)", None, 0.55, 0.01, 0.57),
        ("phosphorus (%)", None, 0.035, 0.005, 0.037),
        ("sulfur (%)", None, 0.035, 0.002, 0.036),
    ],
    "surface": [
        ("roughness Ra (um)", 0.6, 1.9, 0.5, 2.0),
        ("waviness Wa (um)", None, 0.8, 0.1, 0.85),
        ("flatness (I-units)", None, 15, 0, 16),
        ("oil film (g/m2)", 0.5, 1.5, 0.4, 1.6),
        ("coating weight (g/m2)", 100, 300, 95, 310),
    ],
}

COMPLAINTS = {
    "dimension": [
        "The coil width is outside the tolerance we ordered.",
        "Thickness varies along the length of the coil.",
        "Several coils are much heavier than we ordered.",
    ],
    "surface": [
        "We found long scratches on the coil surface.",
        "There were rust spots when we unpacked the coils.",
        "Scale is still on the surface after pickling.",
    ],
    "mechanical": [
        "The material cracked when we formed it.",
        "Our tests show a lower yield strength than the certificate.",
        "The steel is too hard for our presses.",
    ],
    "delivery": [
        "The delivery arrived later than promised.",
        "We received the wrong coils.",
        "The coils were damaged in transport.",
    ],
}


@dataclass
class _Order:
    customer_id: int
    order_date: date
    grade_code: str
    due_date: date
    coils: int  # coils the order is for
    shipped: list[tuple[date, float]] = field(default_factory=list)  # (dispatch day, tonnes), in dispatch order
    order_id: int = 0
    ordered_tonnes: float = 0.0
    status: str = ""


def write_quality(quality_dir: Path, plant_dir: Path, profile: Profile, end_date: date, seed: int,
                  customers: list[tuple]) -> dict[str, int]:
    """Write every QUALITY_DB table but customers; return their row counts."""
    coils = list(_read(plant_dir / "coils.csv"))
    # coil_id, event type -> event time; coil_events is read once and only these two events are kept.
    events = {(e["coil_id"], e["event_type"]): e["event_time"]
              for e in _read(plant_dir / "coil_events.csv") if e["event_type"] in ("inspected", "dispatched")}
    orders, shipments = _orders(coils, events, customers, profile, end_date, seed)
    counts = {
        "quality_db.customer_orders": _write_orders(quality_dir, orders),
        "quality_db.dispatches": _write_dispatches(quality_dir, shipments, customers, seed),
    }
    counts.update(_write_inspections(quality_dir, coils, events, end_date, seed))
    counts["quality_db.complaints"] = _write_complaints(quality_dir, orders, customers, profile, end_date, seed)
    return counts


def _read(path: Path) -> Iterator[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def _day(event_time: str, end_date: date) -> date:
    return min(date.fromisoformat(event_time[:10]), end_date)


def _orders(coils: list[dict], events: dict, customers: list[tuple], profile: Profile, end_date: date,
            seed: int) -> tuple[list[_Order], list[tuple]]:
    """Orders, and the shipments (order, coil_number, dispatch day, tonnes) in dispatch order.

    Each grade's dispatched coils ship, in dispatch order, against one order until it is full. An order is for
    1-4 shifts' worth of coils and was placed 3-21 days before its first coil was rolled, which gives about
    3 orders a day. The last order of each grade is still in production, and a few orders from the last week
    have nothing shipped yet.
    """
    rng = table_rng(seed, "customer_orders")
    grade_code = {grade_id: code for grade_id, code, _, _ in STEEL_GRADES}
    per_shift = profile.coils_per_mill_shift_day

    def new_order(order_date: date, grade: str) -> _Order:
        due_date = order_date + timedelta(days=rng.randint(21, 42))
        return _Order(rng.choice(customers)[0], order_date, grade, due_date, rng.randint(per_shift, 4 * per_shift))

    dispatched = sorted((c for c in coils if c["status"] == "dispatched"),
                        key=lambda c: events[c["coil_id"], "dispatched"])
    orders, shipments, current = [], [], {}  # current: grade -> the order its coils ship against now
    for c in dispatched:
        grade = grade_code[int(c["grade_id"])]
        order = current.get(grade)
        if order is None or len(order.shipped) == order.coils:
            rolled = date.fromisoformat(c["prod_date"])
            order = current[grade] = new_order(rolled - timedelta(days=rng.randint(3, 21)), grade)
            orders.append(order)
        day, tonnes = _day(events[c["coil_id"], "dispatched"], end_date), float(c["weight_t"])
        order.shipped.append((day, tonnes))
        shipments.append((order, c["coil_number"], day, tonnes))

    for back in range(OPEN_ORDER_DAYS):
        for _ in range(rng.randint(0, 2)):
            orders.append(new_order(end_date - timedelta(days=back), rng.choice(list(grade_code.values()))))

    average_coil = sum(s[3] for s in shipments) / len(shipments)
    for order in orders:
        tonnes = sum(t for _, t in order.shipped)
        if not order.shipped:
            order.status, order.ordered_tonnes = "open", round(order.coils * average_coil, 1)
        elif len(order.shipped) < order.coils:
            order.status, order.ordered_tonnes = "in production", round(tonnes / len(order.shipped) * order.coils, 1)
        else:
            recent = order.shipped[-1][0] > end_date - timedelta(days=SHIPPED_DAYS)
            order.status, order.ordered_tonnes = "shipped" if recent else "closed", round(tonnes, 1)

    orders.sort(key=lambda o: o.order_date)
    for order_id, order in enumerate(orders, start=1):
        order.order_id = order_id
    return orders, shipments


def _write_orders(quality_dir: Path, orders: list[_Order]) -> int:
    columns = ["order_id", "order_number", "customer_id", "order_date", "grade_code", "ordered_tonnes", "due_date", "status"]
    with csv_table(quality_dir, "customer_orders", columns) as w:
        for o in orders:
            w.row(o.order_id, f"SO-{o.order_id:05d}", o.customer_id, o.order_date, o.grade_code, o.ordered_tonnes,
                  o.due_date, o.status)
    return w.count


def _write_dispatches(quality_dir: Path, shipments: list[tuple], customers: list[tuple], seed: int) -> int:
    """Each customer takes delivery at one site; a coil goes on one of 100 trucks."""
    rng = table_rng(seed, "dispatches")
    site = {customer_id: f"{rng.choice(CITIES[country])}, {country}" for customer_id, _, country, _ in customers}
    columns = ["dispatch_id", "order_id", "coil_number", "dispatch_date", "tonnes", "truck_number", "destination"]
    with csv_table(quality_dir, "dispatches", columns) as w:
        for order, coil_number, day, tonnes in shipments:
            w.row(w.count + 1, order.order_id, coil_number, day, tonnes, f"TRK-{rng.randint(100, 199)}",
                  site[order.customer_id])
    return w.count


def _write_inspections(quality_dir: Path, coils: list[dict], events: dict, end_date: date, seed: int) -> dict[str, int]:
    """Write inspections, defects, lab_tests and test_results together, one coil at a time.

    Scrapped coils are rejected and 5% of the others are put on hold; only those get 1-3 defects.
    About one coil in ten has a lab test, sampled on its inspection day, with 3-5 results.
    """
    rng = table_rng(seed, "inspections")
    defect_rng = table_rng(seed, "defects")
    lab_rng = table_rng(seed, "lab_tests")
    result_rng = table_rng(seed, "test_results")
    mill_code = {mill_id: code for mill_id, code, *_ in MILLS}

    with (
        csv_table(quality_dir, "inspections",
                  ["inspection_id", "coil_number", "mill_code", "inspection_date", "inspector", "result"]) as inspections,
        csv_table(quality_dir, "defects",
                  ["defect_id", "inspection_id", "defect_type", "severity", "length_mm"]) as defects,
        csv_table(quality_dir, "lab_tests",
                  ["test_id", "coil_number", "test_type", "sample_date", "lab"]) as tests,
        csv_table(quality_dir, "test_results",
                  ["result_id", "test_id", "property", "value", "spec_min", "spec_max", "within_spec"]) as results,
    ):
        for c in coils:
            day = _day(events[c["coil_id"], "inspected"], end_date)
            if c["status"] == "scrapped":
                result = "reject"
            else:
                result = "hold" if rng.random() < HOLD_SHARE else "pass"
            inspection_id = inspections.count + 1
            inspections.row(inspection_id, c["coil_number"], mill_code[int(c["mill_id"])], day, rng.choice(INSPECTORS), result)

            if result != "pass":
                severities = ["major", "critical"] if result == "reject" else ["minor", "major"]
                for _ in range(defect_rng.randint(1, 3)):
                    length = None if defect_rng.random() < 0.1 else round(defect_rng.uniform(5, 1500), 1)
                    defects.row(defects.count + 1, inspection_id, defect_rng.choice(DEFECT_TYPES),
                                defect_rng.choice(severities), length)

            if lab_rng.random() < LAB_TEST_SHARE:
                test_id, test_type = tests.count + 1, lab_rng.choice(list(TEST_PROPERTIES))
                tests.row(test_id, c["coil_number"], test_type, day, lab_rng.choice(LABS))
                for prop, spec_min, spec_max, low, high in result_rng.sample(TEST_PROPERTIES[test_type], result_rng.randint(3, 5)):
                    value = round(result_rng.uniform(low, high), 3)
                    within = (spec_min is None or value >= spec_min) and (spec_max is None or value <= spec_max)
                    results.row(results.count + 1, test_id, prop, value, spec_min, spec_max, within)

    return {"quality_db.inspections": inspections.count, "quality_db.defects": defects.count,
            "quality_db.lab_tests": tests.count, "quality_db.test_results": results.count}


def _write_complaints(quality_dir: Path, orders: list[_Order], customers: list[tuple], profile: Profile,
                      end_date: date, seed: int) -> int:
    """About one complaint every 3 days. Most are about an order shipped in the 30 days before; the rest name no order.

    Complaints from the last 7 days are open, those up to 30 days old are being investigated, older ones are closed.
    """
    rng = table_rng(seed, "complaints")
    columns = ["complaint_id", "customer_id", "order_id", "complaint_date", "category", "status", "description"]
    with csv_table(quality_dir, "complaints", columns) as w:
        for back in range(profile.days - 1, -1, -1):
            day = end_date - timedelta(days=back)
            if rng.random() >= COMPLAINT_CHANCE:
                continue
            shipped = [o for o in orders if o.shipped and day - timedelta(days=30) <= o.shipped[-1][0] < day]
            order = rng.choice(shipped) if shipped and rng.random() < 0.8 else None
            customer_id = order.customer_id if order else rng.choice(customers)[0]
            category = rng.choice(list(COMPLAINTS))
            status = "open" if back < 7 else "investigating" if back < 30 else "closed"
            w.row(w.count + 1, customer_id, order.order_id if order else None, day, category, status,
                  rng.choice(COMPLAINTS[category]))
    return w.count
