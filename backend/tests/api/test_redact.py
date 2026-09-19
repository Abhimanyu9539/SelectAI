import copy

from selectai.api.redact import redact_for

DATA = {
    "a": 1,
    "query": {"sql": "x", "rows": 2},
    "narrower": {"sql": "y", "label": "z"},
    "list": [{"final_sql": "q"}],
}


def test_staff_loses_every_sql_key_at_any_depth():
    assert redact_for("staff", DATA) == {
        "a": 1,
        "query": {"rows": 2},
        "narrower": {"label": "z"},
        "list": [{}],
    }


def test_staff_loses_narrower_sql_and_keeps_other_values():
    data = {"narrower_sql": "s", "b": [1, "x", None, {"c": True}]}
    assert redact_for("staff", data) == {"b": [1, "x", None, {"c": True}]}


def test_staff_redaction_returns_a_copy():
    data = copy.deepcopy(DATA)
    redact_for("staff", data)
    assert data == DATA


def test_admin_gets_the_data_unchanged():
    assert redact_for("admin", DATA) is DATA
