"""A single number is shown as a KPI tile, and its comparison line comes from the SQL, so a refresh updates it."""

from selectai.agent.prompts import RULES


def test_rules_put_a_kpis_number_unit_and_comparison_where_the_tile_reads_them():
    for phrase in ("use a kpi chart", "column in y[0]", "its unit in y_unit", "name that column in x"):
        assert phrase in RULES
