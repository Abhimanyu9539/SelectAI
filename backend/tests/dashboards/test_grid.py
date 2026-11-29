"""Where a new report goes on the 12-column grid."""

import pytest

from selectai.agent.specs import ChartSpec
from selectai.dashboards.store import GridItem, default_size, fits_grid, next_slot
from tests.fixtures.answers import GOOD_ANSWER

FOUR_TILES = [GridItem(x, 0, 3, 2) for x in (0, 3, 6, 9)]


@pytest.mark.parametrize(
    "items, size, slot",
    [
        ([], (3, 2), (0, 0)),
        ([GridItem(0, 0, 3, 2)], (3, 2), (3, 0)),
        (FOUR_TILES, (6, 6), (0, 2)),
        ([GridItem(0, 0, 12, 6)], (6, 6), (0, 6)),
        ([GridItem(3, 0, 3, 2)], (3, 2), (0, 0)),
        # The gap at the right of the first row is 3 wide: a tile fits there, a chart doesn't.
        ([GridItem(0, 0, 9, 6)], (3, 2), (9, 0)),
        ([GridItem(0, 0, 9, 6)], (6, 6), (0, 6)),
        # Under the tile, beside the tall chart.
        ([GridItem(0, 0, 6, 2), GridItem(6, 0, 6, 6)], (6, 6), (0, 2)),
    ],
)
def test_a_report_goes_in_the_first_gap_it_fits(items, size, slot):
    assert next_slot(items, *size) == slot


def test_a_kpi_tile_starts_smaller_than_other_reports():
    line = ChartSpec.model_validate(GOOD_ANSWER["chart"])

    assert default_size(line.model_copy(update={"type": "kpi"})) == (3, 2)
    assert default_size(line) == (6, 6)
    assert default_size(None) == (6, 6)


@pytest.mark.parametrize(
    "x, y, w, h, fits",
    [
        (0, 0, 1, 1, True),
        (0, 0, 12, 20, True),
        (9, 500, 3, 2, True),
        (-1, 0, 3, 2, False),
        (0, -1, 3, 2, False),
        (0, 0, 0, 2, False),
        (0, 0, 13, 2, False),
        (8, 0, 6, 2, False),
        (0, 0, 3, 0, False),
        (0, 0, 3, 21, False),
    ],
)
def test_a_box_must_fit_the_grid(x, y, w, h, fits):
    assert fits_grid(GridItem(x, y, w, h)) is fits
