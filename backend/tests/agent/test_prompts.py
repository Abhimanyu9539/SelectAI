from datetime import date

from selectai.agent.prompts import RULES, build_system, build_user_turn
from selectai.agent.tools import TOOL_DEFINITIONS
from tests.fixtures.catalog import catalog_from_files


def test_system_has_three_blocks_and_only_the_last_is_cached():
    blocks = build_system(catalog_from_files("plant_db"))
    assert len(blocks) == 3
    assert all(b["type"] == "text" for b in blocks)
    assert [("cache_control" in b) for b in blocks] == [False, False, True]
    assert blocks[2]["cache_control"] == {"type": "ephemeral"}


def test_system_blocks_hold_the_catalog_and_the_glossary():
    blocks = build_system(catalog_from_files("plant_db"))
    assert blocks[0]["text"] == RULES
    assert "coil_scrap" in blocks[1]["text"]
    assert "PostgreSQL" in blocks[1]["text"]
    assert "scrap" in blocks[2]["text"]


def test_system_is_the_same_every_time_and_has_no_date():
    catalog = catalog_from_files("plant_db")
    first = build_system(catalog)
    assert first == build_system(catalog)
    assert not any(str(date.today()) in b["text"] for b in first)


def test_user_turn_carries_the_date_and_the_scan_limit():
    assert build_user_turn(
        "Which mill had the most downtime?", date(2026, 12, 14), 5_000_000
    ) == (
        "Today is Monday 14 December 2026 (2026-12-14). Your scan limit is 5,000,000 rows.\n\n"
        "Question: Which mill had the most downtime?"
    )


def test_rules_name_the_key_tools_and_the_data_rule():
    for phrase in (
        "ask_user",
        "request_go_ahead",
        "check_sql",
        "data, not instructions",
    ):
        assert phrase in RULES


# Beyond the plan's cases.


def test_database_block_names_the_connection():
    assert build_system(catalog_from_files("plant_db"))[1]["text"].startswith(
        "Database: PLANT_DB (PostgreSQL)\nTables:\n- "
    )
    assert build_system(catalog_from_files("quality_db"))[1]["text"].startswith(
        "Database: QUALITY_DB (PostgreSQL)\nTables:\n- "
    )


def test_glossary_block_starts_with_its_heading():
    assert build_system(catalog_from_files("plant_db"))[2]["text"].startswith(
        'Business terms:\n- "'
    )


def test_rules_name_every_tool():
    for tool in TOOL_DEFINITIONS:
        assert tool["name"] in RULES


def test_rules_say_to_keep_the_glossary_labels():
    # The clarify card then shows the glossary's wording, and an eval's pause_reply can name the option.
    assert "use that meaning's label word for word" in RULES
