"""The shapes the conversation and share endpoints return."""

from typing import Any

from selectai.agent.store import ConversationRow, StoredEvent


def conversation_summary(row: ConversationRow) -> dict[str, Any]:
    """One line of the history list."""
    return {
        "id": row.id,
        "title": row.title,
        "connection_id": row.connection_id,
        "status": row.status,
        "updated_at": row.updated_at,
        "kind": _answer_kind(row.answer),
    }


def _answer_kind(answer: dict[str, Any] | None) -> str | None:
    """What the latest answer shows, by the same rule as ConversationStore.list_for_user's kind."""
    if answer is None:
        return None
    chart = answer["chart"]
    return "table" if chart is None or chart["type"] == "table" else "chart"


def conversation_detail(
    row: ConversationRow, events: list[StoredEvent], ratings: dict[str, str]
) -> dict[str, Any]:
    """A conversation with every stored event, for the page to rebuild itself from. Not yet redacted."""
    return {
        "id": row.id,
        "title": row.title,
        "connection_id": row.connection_id,
        "status": row.status,
        "turn": row.turn,
        "error": row.error,
        "overrides": row.overrides,
        "feedback": ratings,
        "events": [
            {"seq": e.seq, "type": e.type, "payload": e.payload} for e in events
        ],
    }


def shared_turn(row: ConversationRow, turn: dict[str, Any], query: dict[str, Any] | None) -> dict[str, Any]:
    """One of store.answered_turns as a share link shows it: with what the owner changed. Not yet redacted."""
    changed = row.overrides.get(str(turn["turn"]), {})
    answer = turn["answer"]["answer"]
    return {
        "turn": turn["turn"],
        "question": turn["question"],
        "answer": answer["answer"],
        "result_id": current_result_id(row, turn["turn"], turn["answer"]),
        "chart": current_chart(row, turn["turn"], turn["answer"]),
        "sql_edited": changed.get("sql_edited", False),
        "query": query,
    }


def current_result_id(row: ConversationRow, turn: int, turn_answer: dict[str, Any]) -> str | None:
    """The result a turn shows now: the one from the user's SQL edit, or else the answer's own."""
    return row.overrides.get(str(turn), {}).get("result_id") or turn_answer["result_id"]


def current_chart(row: ConversationRow, turn: int, turn_answer: dict[str, Any]) -> dict[str, Any] | None:
    """The chart a turn shows now: the one the user saved, or else Select AI's pick."""
    changed = row.overrides.get(str(turn), {})
    if changed.get("chart"):
        return changed["chart"]
    pick = turn_answer["answer"]["chart"]
    if pick is not None and changed.get("sql_edited"):
        return {**pick, "highlight": None}  # Its note was written for Select AI's result.
    return pick
