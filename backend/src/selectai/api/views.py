"""The shapes the conversation endpoints return."""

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
    }


def conversation_detail(
    row: ConversationRow, events: list[StoredEvent]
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
        "events": [
            {"seq": e.seq, "type": e.type, "payload": e.payload} for e in events
        ],
    }


def current_result_id(row: ConversationRow, turn: int, turn_answer: dict[str, Any]) -> str | None:
    """The result a turn shows now: the one from the user's SQL edit, or else the answer's own."""
    return row.overrides.get(str(turn), {}).get("result_id") or turn_answer["result_id"]
