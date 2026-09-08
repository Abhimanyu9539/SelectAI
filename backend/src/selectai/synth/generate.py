from datetime import date
from pathlib import Path

from selectai.synth.csv_out import csv_table
from selectai.synth.plant import MILLS, SHIFTS, STEEL_GRADES, write_production
from selectai.synth.profiles import PROFILES, table_rng
from selectai.synth.quality import write_quality

CUSTOMER_COUNT = 40
NAME_FIRST = [
    "Apex", "Baltic", "Crown", "Delta", "Eastfield", "Granite", "Harbor", "Keystone",
    "Lakeside", "Meridian", "Northgate", "Orion", "Pioneer", "Ridgeway", "Summit", "Westbrook",
]
NAME_SECOND = ["Industries", "Metals", "Fabrication", "Components", "Engineering", "Group"]
COUNTRIES = ["Germany", "Poland", "Czech Republic", "Austria", "Italy", "France", "Netherlands", "Sweden"]
SEGMENTS = ["automotive", "construction", "energy", "packaging"]


def _customers(seed: int) -> list[tuple]:
    rng = table_rng(seed, "customers")
    names = rng.sample([f"{a} {b}" for a in NAME_FIRST for b in NAME_SECOND], CUSTOMER_COUNT)
    return [(i, name, rng.choice(COUNTRIES), rng.choice(SEGMENTS)) for i, name in enumerate(names, start=1)]


def _write(counts: dict[str, int], out_dir: Path, db: str, table: str, columns: list[str], rows: list[tuple]) -> None:
    with csv_table(out_dir / db, table, columns) as w:
        for r in rows:
            w.row(*r)
    counts[f"{db}.{table}"] = w.count


def build(profile: str, end_date: date, seed: int, out_dir: Path) -> dict[str, int]:
    """Write out_dir/plant_db/<table>.csv and out_dir/quality_db/<table>.csv; return row counts keyed "<db>.<table>"."""
    (out_dir / "plant_db").mkdir(parents=True, exist_ok=True)
    (out_dir / "quality_db").mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    _write(counts, out_dir, "plant_db", "mills", ["mill_id", "mill_code", "name", "mill_type", "capacity_tpd"], MILLS)
    _write(counts, out_dir, "plant_db", "shifts", ["shift_id", "shift_code", "name", "start_time", "end_time"], SHIFTS)
    _write(counts, out_dir, "plant_db", "steel_grades", ["grade_id", "grade_code", "family", "min_yield_mpa"], STEEL_GRADES)
    counts.update(write_production(out_dir / "plant_db", PROFILES[profile], end_date, seed))
    customers = _customers(seed)
    _write(counts, out_dir, "quality_db", "customers", ["customer_id", "name", "country", "segment"], customers)
    # QUALITY_DB reads back the coils and coil events written above.
    counts.update(write_quality(out_dir / "quality_db", out_dir / "plant_db", PROFILES[profile], end_date, seed, customers))
    return counts
