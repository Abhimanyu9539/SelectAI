import hashlib
from datetime import date, datetime
from selectai.synth.csv_out import csv_table
from selectai.synth.generate import build

END = date(2026, 12, 13)

def digests(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*.csv"))}

def test_same_seed_same_files(tmp_path):
    a = build("small", END, 42, tmp_path / "a"); b = build("small", END, 42, tmp_path / "b")
    assert a == b and digests(tmp_path / "a") == digests(tmp_path / "b")

def test_other_seed_differs(tmp_path):
    build("small", END, 42, tmp_path / "a"); build("small", END, 7, tmp_path / "b")
    assert digests(tmp_path / "a") != digests(tmp_path / "b")

def test_reference_tables(small_build):
    _, counts = small_build
    assert counts["plant_db.mills"] == 4 and counts["plant_db.shifts"] == 3
    assert counts["plant_db.steel_grades"] == 8 and counts["quality_db.customers"] == 40

def test_csv_table_formats_values(tmp_path):
    with csv_table(tmp_path, "t", ["a", "b", "c", "d", "e"]) as w:
        w.row(None, True, False, date(2026, 12, 13), datetime(2026, 12, 13, 6, 30))
    assert w.count == 1
    lines = (tmp_path / "t.csv").read_text(encoding="utf-8").splitlines()
    assert lines == ["a,b,c,d,e", ",1,0,2026-12-13,2026-12-13 06:30:00"]
