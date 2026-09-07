import csv
from datetime import date
from pathlib import Path

import pytest

from selectai.synth.generate import build

END = date(2026, 12, 13)


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="session")
def small_build(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("small_build")
    counts = build("small", END, 42, out_dir)
    return out_dir, counts
