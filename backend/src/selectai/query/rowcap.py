"""Row cap: no query returns more than `limit` rows."""

from sqlglot import exp

from selectai.query.parse import ParsedQuery


def apply_row_cap(parsed: ParsedQuery, limit: int) -> str:
    """SQL ready to run, with LIMIT set to min(existing limit, limit). Callers pass row_cap + 1."""
    query = parsed.expression
    existing = query.args.get("limit")
    if existing is None:
        return query.limit(limit, copy=True).sql(dialect=parsed.dialect)

    n = _whole_number(existing)
    if n is None:
        wrapped = exp.select("*").from_(query.subquery("capped", copy=True)).limit(limit)
        return wrapped.sql(dialect=parsed.dialect)
    return query.limit(min(n, limit), copy=True).sql(dialect=parsed.dialect)


def _whole_number(node: exp.Expression) -> int | None:
    """n from `LIMIT n` or `FETCH FIRST n ROWS ONLY`; None for anything else (LIMIT ALL, an expression, WITH TIES)."""
    if isinstance(node, exp.Fetch):
        options = node.args.get("limit_options")
        if options and options.args.get("with_ties"):
            return None
        count = node.args.get("count")
        if count is None:  # FETCH FIRST ROW ONLY
            return 1
    else:
        count = node.expression
    if isinstance(count, exp.Literal) and not count.is_string and count.this.isdigit():
        return int(count.this)
    return None
