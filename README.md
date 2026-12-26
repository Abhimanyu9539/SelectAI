# Select AI

Ask a steel plant's databases questions in plain English. An agent writes the SQL, and every query passes the same
checks before it touches the data.

**[See the project page](https://abhimanyu9539.github.io/SelectAI/)**: a real query you can approve or cancel, a
recorded demo, the agent's tools, the architecture, the evals and the decisions behind them. It
also has [engineering notes](https://abhimanyu9539.github.io/SelectAI/engineering.html) for each area, and a page of
[issues and fixes](https://abhimanyu9539.github.io/SelectAI/issues.html).

The data is synthetic. It was generated for this project: PLANT_DB with 10 production tables and QUALITY_DB with 8
quality tables.

## What it does

- **Answers questions** with a short text, a table and a chart, and shows each step while it works.
- **Asks when a question is unclear.** "Scrap" can mean tonnes of coil or a count of rejected slabs.
- **Stops before a large query.** You see how many rows it would read, and you run it, take a smaller one or cancel.
- **Keeps answers useful.** Save and rerun them on today's data, edit the chart, or share a link.
- **Builds dashboards** that refresh on a schedule, with an optional one-line insight for each report.
- **Learns from review.** Admins turn rated answers into verified examples, which the agent follows.

## How a query is kept safe

Every query takes the same route, whether the agent, an admin, a saved query or a dashboard sent it:

1. a database login that can only read
2. a parser that accepts exactly one SELECT
3. a list of the tables and columns this person may see
4. a cap of 1,000 rows
5. an estimate of the rows it would read, from the database's own plan
6. a person's go-ahead if that is over their limit, valid for that exact query only

A timeout sits behind all of them. Staff don't get the query behind an answer: the server removes it.

## Built with

- **Agent:** a hand-written loop with seven tools on the Anthropic Python SDK, using Claude Sonnet 5.5 through OpenRouter
- **Backend:** Python 3.12, FastAPI, SQLAlchemy, sqlglot, Celery, Redis, PostgreSQL 16
- **Frontend:** Next.js 16, React 19, Tailwind 4, ECharts
- **Tracing:** OpenTelemetry and Jaeger

## Run it

You need Docker, Python 3.12, Node.js and an OpenRouter API key. The steps are in
[backend/README.md](backend/README.md): setup in 1 to 8, then the worker, API and web app in 9, 10 and 12. Step 14 runs
the whole app in Docker.

## Status

Phases 1 to 3 are built: asking, reusing answers, and dashboards. Planned, not built: alerts and digests, questions
across databases, more database engines, a sandbox for Python analysis, and an MCP server.
