"""What Claude sends to each tool. The tool definitions' input schemas are built from these models."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Sql = Annotated[
    str,
    Field(
        description="A date that depends on today is written with the placeholder '{today}', braces included, as in "
        "DATE '{today}' - 14. The app puts that day's date there on every run."
    ),
]


class SearchSchemaInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[str]


class DescribeTablesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tables: list[str]


class SampleValuesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str
    column: str


class AskUserOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    detail: str
    tables: list[str]


class AskUserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    options: list[AskUserOption]


class CheckSqlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: Sql


class RequestGoAheadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: Sql
    reason: str
    narrower_sql: Sql
    narrower_label: str


class RunSqlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: Sql
