from selectai.evals.grade import Grade, grade_no_data, grade_result, normalize_value
from selectai.query.results import build_result


def result(names, rows, truncated=False):
    return build_result(names, rows, truncated, 0.1)


# These pass.


def test_same_values_under_different_column_names_and_order():
    expected = result(["mill", "downtime_min"], [("Mill 1", 30), ("Mill 2", 45)])
    actual = result(["minutes", "name"], [(30, "Mill 1"), (45, "Mill 2")])
    assert grade_result(expected, actual, ordered=False).passed


def test_numbers_match_to_two_decimals():
    assert grade_result(
        result(["avg"], [(1.0,)]), result(["avg"], [(1.004,)]), ordered=False
    ).passed


def test_text_matches_whatever_the_case_and_spaces():
    assert grade_result(
        result(["mill"], [("Mill 3",)]), result(["mill"], [("mill 3 ",)]), ordered=False
    ).passed


def test_an_extra_actual_column_is_fine():
    expected = result(["mill"], [("Mill 1",), ("Mill 2",)])
    actual = result(["mill_id", "mill"], [(1, "Mill 1"), (2, "Mill 2")])
    assert grade_result(expected, actual, ordered=False).passed


def test_two_identical_expected_columns():
    expected = result(["a", "b"], [(1, 1), (2, 2)])
    actual = result(["x", "y"], [(2, 2), (1, 1)])
    assert grade_result(expected, actual, ordered=False).passed


def test_wrong_order_passes_when_not_ordered():
    expected = result(["mill"], [("Mill 1",), ("Mill 2",)])
    actual = result(["mill"], [("Mill 2",), ("Mill 1",)])
    assert grade_result(expected, actual, ordered=False).passed


# These fail.


def test_a_missing_column():
    expected = result(["mill", "downtime_min"], [("Mill 1", 30)])
    actual = result(["mill"], [("Mill 1",)])
    assert grade_result(expected, actual, ordered=False) == Grade(
        False, "no column matches downtime_min"
    )


def test_a_different_row_count():
    expected = result(["n"], [(1,), (2,)])
    actual = result(["n"], [(1,)])
    assert grade_result(expected, actual, ordered=False) == Grade(
        False, "row count 1 != 2"
    )


def test_a_truncated_result():
    expected = result(["n"], [(1,)])
    actual = result(["n"], [(1,)], truncated=True)
    assert grade_result(expected, actual, ordered=False) == Grade(False, "truncated")


def test_wrong_order_fails_when_ordered():
    expected = result(["mill"], [("Mill 1",), ("Mill 2",)])
    actual = result(["mill"], [("Mill 2",), ("Mill 1",)])
    assert grade_result(expected, actual, ordered=True) == Grade(
        False, "no column matches mill"
    )


def test_columns_that_match_but_come_from_mismatched_rows():
    expected = result(["n", "t"], [(1, "a"), (2, "b")])
    actual = result(["n", "t"], [(1, "b"), (2, "a")])
    assert grade_result(expected, actual, ordered=False) == Grade(False, "rows differ")


# grade_no_data


def test_no_data_passes_for_no_result():
    assert grade_no_data(None).passed


def test_no_data_passes_for_zero_rows():
    assert grade_no_data(result(["n"], [])).passed


def test_no_data_passes_for_a_zero():
    assert grade_no_data(result(["n"], [(0,)])).passed


def test_no_data_fails_for_a_number():
    assert not grade_no_data(result(["n"], [(5,)])).passed


# Beyond the plan's cases.


def test_normalize_value():
    assert normalize_value(3) == 3.0
    assert normalize_value(2.345678) == 2.35
    assert normalize_value("  Mill 3 ") == "mill 3"
    assert normalize_value(True) is True
    assert normalize_value(None) is None


def test_each_expected_column_needs_its_own_actual_column():
    expected = result(["a", "b"], [(1, 1), (2, 2)])
    actual = result(["x"], [(1,), (2,)])
    assert grade_result(expected, actual, ordered=False) == Grade(
        False, "no column matches b"
    )


def test_columns_with_nulls_and_mixed_values_still_compare():
    expected = result(["note"], [(None,), ("a",), (1,)])
    actual = result(["note"], [(1,), (None,), ("A",)])
    assert grade_result(expected, actual, ordered=False).passed


def test_no_data_passes_when_every_value_is_zero_or_null():
    assert grade_no_data(result(["a", "b"], [(0, None), (None, 0.0)])).passed
