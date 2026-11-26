"""Verified examples in the system prompt: a fourth block, only when there are any."""

from dataclasses import replace

from selectai.agent.prompts import RULES, build_system
from selectai.catalog.catalog import ExampleEntry, render_catalog_text, render_glossary_text
from tests.fixtures.catalog import catalog_from_files

EXAMPLES = [
    ExampleEntry("Which mills are there?", "SELECT mill_code, name\nFROM mills", ["mills"]),
    ExampleEntry("How many coils are there?", "SELECT COUNT(*) FROM coils\n", ["coils"]),
]


def with_examples(examples):
    return replace(catalog_from_files("plant_db"), examples=examples)


def test_examples_are_a_fourth_block_and_only_that_one_is_cached():
    blocks = build_system(with_examples(EXAMPLES))

    assert [("cache_control" in b) for b in blocks] == [False, False, False, True]
    assert blocks[3] == {
        "type": "text",
        "text": (
            "Verified examples (questions answered correctly before, with their SQL):\n"
            "\n"
            "Q: Which mills are there?\n"
            "SQL:\n"
            "SELECT mill_code, name\n"
            "FROM mills\n"
            "\n"
            "Q: How many coils are there?\n"
            "SQL:\n"
            "SELECT COUNT(*) FROM coils"
        ),
        "cache_control": {"type": "ephemeral"},
    }


def test_the_blocks_are_the_same_every_time():
    assert build_system(with_examples(EXAMPLES)) == build_system(with_examples(list(EXAMPLES)))


def test_without_examples_the_prompt_has_the_three_blocks_of_phase_1():
    catalog = catalog_from_files("plant_db")
    three = [
        {"type": "text", "text": RULES},
        {"type": "text", "text": "Database: PLANT_DB (PostgreSQL)\nTables:\n" + render_catalog_text(catalog)},
        {
            "type": "text",
            "text": "Business terms:\n" + render_glossary_text(catalog),
            "cache_control": {"type": "ephemeral"},
        },
    ]

    assert build_system(catalog) == three
    assert build_system(with_examples([])) == three


def test_the_rules_say_how_to_use_an_example():
    assert (
        "When a verified example matches the question, follow its tables and filters, but still check names with the "
        "tools and use today's dates."
    ) in RULES
