"""The live event stream of one conversation, as server-sent events.

The order of work leaves no gap and sends nothing twice: subscribe to the bus first, then replay the stored
events after the client's last one, then stream live events, skipping any the replay already sent.
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from sse_starlette import EventSourceResponse, ServerSentEvent

from selectai.agent import events as ev
from selectai.api.deps import SignedIn, owned_conversation
from selectai.api.redact import redact_for

router = APIRouter(prefix="/conversations", tags=["events"])

TURN_ENDING = frozenset(
    {ev.ANSWER_COMPLETED, ev.ERROR, ev.CLARIFY_REQUESTED, ev.APPROVAL_REQUESTED}
)
STREAM_END = "stream.end"  # sent last, so the browser knows to close
HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


def should_send(seq: int, last_sent: int) -> bool:
    """A transient event (seq 0) always goes; a stored one only if it is newer than the last one sent."""
    return seq == 0 or seq > last_sent


@router.get("/{conversation_id}/events")
async def stream_events(
    conversation_id: uuid.UUID,
    request: Request,
    user: SignedIn,
    after: int = 0,
    last_event_id: Annotated[int | None, Header()] = None,
) -> EventSourceResponse:
    """The events after `after` (the Last-Event-ID header wins), then live ones until the turn ends."""
    state = request.app.state
    row = await owned_conversation(state, user, conversation_id)
    start = last_event_id if last_event_id is not None else after
    return EventSourceResponse(
        _messages(state, user.role, row.id, start), headers=HEADERS
    )


async def _messages(
    state, role: str, conversation_id: uuid.UUID, after: int
) -> AsyncIterator[ServerSentEvent]:
    queue = state.bus.subscribe(conversation_id)
    try:
        # Read after subscribing: if the turn ends later than this, its last event is in the queue.
        row = await state.store.get(conversation_id)
        last_sent = after
        for e in await state.store.events_after(conversation_id, after):
            yield _message(role, e.seq, e.type, e.payload)
            last_sent = e.seq
        if row is not None and row.status == "running":
            while True:
                e = await queue.get()
                if should_send(e.seq, last_sent):
                    yield _message(role, e.seq, e.type, e.payload)
                    last_sent = max(last_sent, e.seq)
                # Also when the replay already sent it: the turn is over either way.
                if e.type in TURN_ENDING:
                    break
        yield _message(role, 0, STREAM_END, {})
    finally:
        state.bus.unsubscribe(conversation_id, queue)


def _message(
    role: str, seq: int, type: str, payload: dict[str, Any]
) -> ServerSentEvent:
    """One SSE message: no event field, so the browser's onmessage gets them all; no id for seq 0."""
    data = {"seq": seq, "type": type, "payload": redact_for(role, payload)}
    return ServerSentEvent(json.dumps(data), id=str(seq) if seq else None)
