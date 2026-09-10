"""search_schema: find the tables and business terms that match the words in a question."""

import re
from dataclasses import dataclass
from typing import Literal

from selectai.catalog.catalog import Catalog
from selectai.catalog.glossary import GlossaryEntry

MAX_TABLES = 10


@dataclass
class TableMatch:
    name: str
    description: str
    matched_columns: list[str]
    strength: Literal["strong", "partial"]


@dataclass
class SearchResult:
    tables: list[TableMatch]
    glossary: list[GlossaryEntry]


def tokens(text: str) -> set[str]:
    """Lowercase words of 3+ characters, each with one trailing "s" removed: "Coil_Events" -> {"coil", "event"}."""
    words = [w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) >= 3]
    return {w.removesuffix("s") for w in words}


def search_schema(c: Catalog, terms: list[str]) -> SearchResult:
    """Score each table against the terms; return the best 10 and the glossary entries the terms name.

    +3 if a term is a word of the table name, +2 per column whose name has the term (that column is a match),
    +1 if a term is a word in the table's or its columns' descriptions. 3 or more is strong, less is partial.
    """
    wanted = set().union(*(tokens(t) for t in terms))
    scored = []
    for table in c.tables:
        matched = [col.name for col in table.columns if wanted & tokens(col.name)]
        score = 2 * len(matched)
        if wanted & tokens(table.name):
            score += 3
        if wanted & tokens(" ".join([table.description, *(col.description for col in table.columns)])):
            score += 1
        if score:
            strength = "strong" if score >= 3 else "partial"
            scored.append((score, TableMatch(table.name, table.description, matched, strength)))

    scored.sort(key=lambda s: (-s[0], s[1].name))
    glossary = [e for e in c.glossary if wanted & tokens(e.term)]
    return SearchResult([match for _, match in scored[:MAX_TABLES]], glossary)
