from selectai.query.estimate import describe_duration, estimate_seconds, rows_scanned_from_plan


def test_estimate_seconds():
    assert estimate_seconds(1_000_000, 500_000) == 2.0


def test_describe_duration():
    assert describe_duration(0.4) == "under a second"
    assert describe_duration(45) == "about 45 seconds"
    assert describe_duration(130) == "about 2 minutes"


# Beyond the plan's cases: the plan-walking rules, on hand-written EXPLAIN (FORMAT JSON) plans.

def test_seq_scan_counts_the_whole_table_and_index_scans_count_plan_rows():
    plan = {"Node Type": "Hash Join", "Plan Rows": 10, "Plans": [
        {"Node Type": "Seq Scan", "Relation Name": "coil_events", "Plan Rows": 500},
        {"Node Type": "Hash", "Plan Rows": 20, "Plans": [
            {"Node Type": "Index Scan", "Relation Name": "coils", "Plan Rows": 20},
        ]},
    ]}
    assert rows_scanned_from_plan(plan, {"coil_events": 138_240.0, "coils": 17_280.0}) == 138_240 + 20


def test_bitmap_index_scan_under_a_bitmap_heap_scan_is_not_counted_twice():
    plan = {"Node Type": "Bitmap Heap Scan", "Relation Name": "coils", "Plan Rows": 300, "Plans": [
        {"Node Type": "Bitmap Index Scan", "Plan Rows": 300},
    ]}
    assert rows_scanned_from_plan(plan, {"coils": 17_280.0}) == 300


def test_never_analyzed_table_falls_back_to_plan_rows():
    # pg_class.reltuples is -1 until the table is first analyzed.
    plan = {"Node Type": "Seq Scan", "Relation Name": "coils", "Plan Rows": 2_550}
    assert rows_scanned_from_plan(plan, {"coils": -1.0}) == 2_550
