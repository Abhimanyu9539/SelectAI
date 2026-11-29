"""Where a new report goes on the 12-column grid."""

import pytest

from selectai.agent.specs import ChartSpec
from selectai.dashboards.store import GridItem, default_size, next_slot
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
