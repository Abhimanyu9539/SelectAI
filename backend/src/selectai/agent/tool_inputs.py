"""What Claude sends to each tool. The tool definitions' input schemas are built from these models."""

from pydantic import BaseModel, ConfigDict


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

    sql: str


class RequestGoAheadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: str
    reason: str
    narrower_sql: str
    narrower_label: str


class RunSqlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: str
