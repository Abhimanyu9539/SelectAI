"""python -m selectai.evals.export_examples --connection plant_db|quality_db

Writes the connection's verified examples to evals/questions/<connection>-verified-draft.yaml, as a draft of eval
cases. The eval runner reads only <connection>.yaml, so a draft never runs by accident.
"""

import argparse
import asyncio
import sys

import yaml

from selectai.appdb.session import make_engine, session_factory
from selectai.catalog.examples import ExampleRow, list_examples
from selectai.config import get_settings
from selectai.evals.format import EvalCase, EvalFile
from selectai.evals.run import CONNECTIONS, QUESTIONS_DIR

HEADER = (
    "# Draft: replace fixed dates with {{today}}, move the cases into {connection_id}.yaml, "
    "then check them with --references-only.\n"
)


class _Dumper(yaml.SafeDumper):
    """Writes text of more than one line as a block, so the SQL reads as in the other question files."""


_Dumper.add_representer(
    str, lambda dumper, s: dumper.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)
)


def draft_text(connection_id: str, examples: list[ExampleRow]) -> str:
    cases = [
        EvalCase(
            id=f"{connection_id}-v{e.id}",
            category="verified",
            question=e.question,
            # The runner fills in {today} with str.format, so every other brace in the SQL is doubled.
            reference_sql=e.sql.replace("{", "{{").replace("}", "}}").replace("{{today}}", "{today}"),
        )
        for e in examples
    ]
    draft = EvalFile(connection_id=connection_id, cases=cases).model_dump(exclude_unset=True)
    return HEADER.format(connection_id=connection_id) + yaml.dump(
        draft, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=120
    )


async def _load(connection_id: str) -> list[ExampleRow]:
    engine = make_engine(get_settings().app_db_url)
    try:
        async with session_factory(engine)() as session:
            return await list_examples(session, connection_id)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m selectai.evals.export_examples")
    parser.add_argument("--connection", choices=CONNECTIONS, required=True)
    connection_id = parser.parse_args(argv).connection
    # psycopg's async mode needs a selector event loop; Windows defaults to Proactor.
    examples = asyncio.run(_load(connection_id), loop_factory=asyncio.SelectorEventLoop)
    if not examples:
        sys.exit(f"{connection_id} has no verified examples.")
    path = QUESTIONS_DIR / f"{connection_id}-verified-draft.yaml"
    path.write_text(draft_text(connection_id, examples), encoding="utf-8")
    print(f"wrote {len(examples)} cases to {path}")


if __name__ == "__main__":
    main()
