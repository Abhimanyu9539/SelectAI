"""A meaning's SQL snippet is free text: it must not tell a role about tables or columns it may not see."""

from dataclasses import replace

import pytest

from selectai.catalog.catalog import filter_catalog
from selectai.catalog.glossary import GlossaryEntry, GlossaryMeaning
from selectai.connections.registry import AccessPolicy
from tests.fixtures.catalog import catalog_from_files

ONLY_MILLS = AccessPolicy(frozenset({"mills"}), frozenset(), 5_000_000)
NO_WEIGHT = AccessPolicy(None, frozenset({"coils.weight_t"}), 5_000_000)
NO_COIL_MILL = AccessPolicy(None, frozenset({"coils.mill_id"}), 5_000_000)  # other tables have a mill_id too


def snippet_for(policy: AccessPolicy, snippet: str) -> str | None:
    """The snippet as this policy leaves it, on a meaning that uses only the mills table."""
    meaning = GlossaryMeaning("Mill count", "Number of mills", ["mills"], [], snippet)
    catalog = replace(catalog_from_files("plant_db"), glossary=[GlossaryEntry("capacity", [meaning])])
    [entry] = filter_catalog(catalog, policy).glossary
    assert entry.meanings[0].label == "Mill count"  # the meaning itself stays
    return entry.meanings[0].sql_snippet


@pytest.mark.parametrize(
    ("policy", "snippet"),
    [
        (ONLY_MILLS, "SELECT COUNT(*) FROM Coils"),
        (ONLY_MILLS, "SUM(scrap_weight_t)"),  # a column that only a hidden table has
        (NO_WEIGHT, "SUM(coils.WEIGHT_T)"),
        (NO_COIL_MILL, "COUNT(coils.mill_id)"),
    ],
    ids=["hidden-table", "column-of-a-hidden-table", "denied-column", "denied-column-visible-elsewhere"],
)
def test_a_snippet_that_names_something_hidden_is_removed(policy, snippet):
    assert snippet_for(policy, snippet) is None


@pytest.mark.parametrize(
    ("policy", "snippet"),
    [
        (ONLY_MILLS, "COUNT(mills.mill_id)"),  # coils has a mill_id too, but this role sees the one of mills
        (ONLY_MILLS, "COUNT(*) AS coils_total"),  # only whole words count
        (NO_WEIGHT, "SUM(coil_scrap.scrap_weight_t)"),
    ],
    ids=["visible-column", "part-of-a-word", "another-column"],
)
def test_any_other_snippet_stays(policy, snippet):
    assert snippet_for(policy, snippet) == snippet
