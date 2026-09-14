"""A final answer that passes validate_answer, and the columns of the result it points at."""

R1_COLUMNS = ["prod_date", "actual_tonnes"]

GOOD_ANSWER: dict = {
    "title": "Daily output at Mill 3",
    "answer": "Mill 3 made 41,820 tonnes over the last 14 days, about 2,987 a day. "
    "The low was 6 Dec at 1,904 tonnes, the day of the roll change.",
    "result_id": "r1",
    "chart": {
        "type": "line",
        "title": "Actual tonnes per day",
        "x": "prod_date",
        "y": [{"column": "actual_tonnes", "label": "Actual tonnes", "style": "solid"}],
        "split_by": None,
        "y_unit": "t",
        "highlight": {"rule": "lowest y", "column": "actual_tonnes", "note": "6 Dec · Mill 3 roll change"},
        "reason": "line, because the x-axis is a date",
    },
    "follow_ups": [
        "How does that compare with the plan?",
        "Which shift made the most?",
        "Show the same for Mill 2.",
    ],
    "tables_used": ["daily_production"],
}
