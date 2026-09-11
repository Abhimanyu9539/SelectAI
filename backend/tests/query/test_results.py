import csv
import io
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

import pytest

from selectai.query.results import build_result, column_stats, dedupe_columns, preview, to_csv, to_json_value


def test_to_json_value():
    assert to_json_value(Decimal("1.50")) == 1.5
    assert to_json_value(float("nan")) is None
    assert to_json_value(datetime(2026, 12, 8, 6, 30, 15, 123)) == "2026-12-08T06:30:15"
    assert to_json_value(b"\x00\xff") == "0x00ff"
    assert to_json_value(True) is True


def test_dedupe_columns():
    assert dedupe_columns(["mill", "mill", "", "mill"]) == ["mill", "mill_2", "column_3", "mill_3"]


def test_empty_result():
    r = build_result(["a"], [], False, 0.1)
    assert preview(r, 50)["rows"] == []
    stats = column_stats(r)[0]
    assert stats.non_null == 0 and stats.min is None
    assert to_csv(r) == "a\r\n"


def test_csv_round_trip_of_awkward_text():
    r = build_result(["note", "missing", "flag", "amount"], [('Mill 3, "north"\nline 2', None, True, Decimal("1.5"))], False, 0.1)
    rows = list(csv.reader(io.StringIO(to_csv(r), newline="")))
    assert rows[1] == ['Mill 3, "north"\nline 2', "", "true", "1.5"]


def test_type_comes_from_first_non_null_value():
    r = build_result(["n"], [(None,), (Decimal("2"),)], False, 0.1)
    assert r.columns[0].type == "number"


def test_preview_keeps_the_row_count():
    r = build_result(["n"], [(i,) for i in range(120)], False, 0.1)
    p = preview(r, 50)
    assert len(p["rows"]) == 50 and p["row_count"] == 120


def test_stats_sum_only_for_numbers():
    r = build_result(["n", "t"], [(1, "b"), (5, "a"), (None, "a")], False, 0.1)
    n, t = column_stats(r)
    assert (n.min, n.max, n.sum, n.non_null) == (1, 5, 6.0, 2)
    assert (t.min, t.max, t.distinct) == ("a", "b", 2)
    assert t.sum is None


# Beyond the plan's cases.

@pytest.mark.parametrize("value,expected", [
    (None, None),
    (7, 7),
    (float("inf"), None),
    (Decimal("NaN"), None),
    (Decimal("Infinity"), None),
    (date(2026, 12, 8), "2026-12-08"),
    (time(6, 30, 15, 500), "06:30:15"),
    (bytes(range(40)), "0x" + bytes(range(32)).hex() + "…"),
    (memoryview(b"\x01"), "0x01"),
    (UUID("12345678-1234-5678-1234-567812345678"), "12345678-1234-5678-1234-567812345678"),
    ([1, 2], "[1, 2]"),
])
def test_to_json_value_other_types(value, expected):
    assert to_json_value(value) == expected


def test_dedupe_does_not_collide_with_an_existing_name():
    assert dedupe_columns(["mill", "mill", "mill_2"]) == ["mill", "mill_2", "mill_2_2"]


def test_column_types():
    r = build_result(["b", "n", "d", "dt", "t", "empty"],
                     [(True, 1.5, date(2026, 1, 1), datetime(2026, 1, 1, 6), time(6), None)], False, 0.1)
    assert [c.type for c in r.columns] == ["boolean", "number", "date", "datetime", "text", "text"]


def test_preview_shape():
    r = build_result(["a", "a"], [(1, None)], True, 0.25)
    p = preview(r, 50)
    assert set(p) == {"result_id", "columns", "row_count", "truncated", "rows", "stats"}
    assert p["columns"] == [{"name": "a", "type": "number"}, {"name": "a_2", "type": "text"}]
    assert p["truncated"] is True and p["rows"] == [[1, None]]
    assert p["stats"][0]["sum"] == 1.0
