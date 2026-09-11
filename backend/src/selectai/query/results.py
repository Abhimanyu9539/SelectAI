"""Result values: database values made JSON-safe, plus stats, preview and CSV."""

import csv
import io
import math
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

JsonValue = None | bool | int | float | str
ColumnType = Literal["number", "text", "date", "datetime", "boolean"]


class ResultColumn(BaseModel):
    name: str
    type: ColumnType


class QueryResult(BaseModel):
    result_id: str
    columns: list[ResultColumn]
    rows: list[list[JsonValue]]
    truncated: bool
    duration_s: float


class ColumnStats(BaseModel):
    name: str
    non_null: int
    distinct: int
    min: JsonValue
    max: JsonValue
    sum: float | None  # number columns only


def to_json_value(v: object) -> JsonValue:
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, (float, Decimal)):
        f = float(v)
        return f if math.isfinite(f) else None  # NaN and ±infinity
    if isinstance(v, datetime):  # before date: a datetime is a date
        return v.replace(tzinfo=None).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, time):
        return v.replace(tzinfo=None).isoformat(timespec="seconds")
    if isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        return "0x" + b[:32].hex() + ("…" if len(b) > 32 else "")
    if isinstance(v, UUID):
        return str(v)
    return str(v)


def dedupe_columns(names: list[str]) -> list[str]:
    """Blank names become column_<position>; repeats become <name>_2, <name>_3, ... never clashing with another name."""
    out: list[str] = []
    for position, name in enumerate(names, start=1):
        base = name if name.strip() else f"column_{position}"
        candidate, n = base, 1
        while candidate in out:
            n += 1
            candidate = f"{base}_{n}"
        out.append(candidate)
    return out


def _column_type(raw_values: list[object]) -> ColumnType:
    v = next((x for x in raw_values if x is not None), None)
    if isinstance(v, bool):  # before int: a bool is an int
        return "boolean"
    if isinstance(v, (int, float, Decimal)):
        return "number"
    if isinstance(v, datetime):
        return "datetime"
    if isinstance(v, date):
        return "date"
    return "text"


def build_result(names: list[str], raw_rows: list[tuple], truncated: bool, duration_s: float) -> QueryResult:
    columns = [
        ResultColumn(name=name, type=_column_type([row[i] for row in raw_rows]))
        for i, name in enumerate(dedupe_columns(names))
    ]
    rows = [[to_json_value(v) for v in row] for row in raw_rows]
    return QueryResult(result_id=str(uuid4()), columns=columns, rows=rows, truncated=truncated, duration_s=duration_s)


def column_stats(r: QueryResult) -> list[ColumnStats]:
    stats = []
    for i, col in enumerate(r.columns):
        values = [row[i] for row in r.rows if row[i] is not None]
        stats.append(ColumnStats(
            name=col.name,
            non_null=len(values),
            distinct=len(set(values)),
            min=min(values) if values else None,
            max=max(values) if values else None,
            sum=float(sum(values)) if col.type == "number" and values else None,
        ))
    return stats


def preview(r: QueryResult, max_rows: int) -> dict:
    return {
        "result_id": r.result_id,
        "columns": [c.model_dump() for c in r.columns],
        "row_count": len(r.rows),
        "truncated": r.truncated,
        "rows": r.rows[:max_rows],
        "stats": [s.model_dump() for s in column_stats(r)],
    }


def to_csv(r: QueryResult) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([c.name for c in r.columns])
    for row in r.rows:
        writer.writerow(["" if v is None else ("true" if v else "false") if isinstance(v, bool) else v for v in row])
    return out.getvalue()
