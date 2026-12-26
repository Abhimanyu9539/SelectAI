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


HIDDEN = "This part contains SQL, which only admins can see."


def test_staff_dont_get_sql_written_inside_a_text():
    data = {
        "answer": "This is the query: SELECT coil_id\nFROM coils ORDER BY prod_date.",
        "follow_ups": ["Why?", "with t as (select 1 from mills) select * from t"],
        "title": "Latest coils",
    }
    assert redact_for("staff", data) == {"answer": HIDDEN, "follow_ups": ["Why?", HIDDEN], "title": "Latest coils"}
    assert redact_for("admin", data) is data


def test_staff_keep_ordinary_sentences_with_the_same_words():
    texts = [
        "Select AI read 120 rows from two tables.",
        "Select a mill from the list, or the period from 1 to 7 December.",
        "The selected coils came from Mill 3.",
        "Mill 3 made 41,820 tonnes, down from 43,000.",
    ]
    assert redact_for("staff", texts) == texts
