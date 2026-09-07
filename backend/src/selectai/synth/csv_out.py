import csv
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path


def _format(value):
    """None -> empty field, booleans -> 0/1, dates -> YYYY-MM-DD, datetimes -> YYYY-MM-DD HH:MM:SS."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, datetime):  # check before date: a datetime is also a date
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return value


class CsvWriter:
    def __init__(self, writer, columns: list[str]):
        self._writer = writer
        self._columns = columns
        self.count = 0

    def row(self, *values) -> None:
        if len(values) != len(self._columns):
            raise ValueError(f"expected {len(self._columns)} values, got {len(values)}")
        self._writer.writerow([_format(v) for v in values])
        self.count += 1


@contextmanager
def csv_table(dir: Path, name: str, columns: list[str]) -> Iterator[CsvWriter]:
    """Write dir/<name>.csv: UTF-8, comma-separated, with a header row."""
    with open(dir / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        yield CsvWriter(writer, columns)
