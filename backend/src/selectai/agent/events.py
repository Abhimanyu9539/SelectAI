"""Turn events: stored so a page that reconnects can replay them, and pushed live to every page watching."""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

from selectai.agent.store import ConversationStore

TURN_STARTED = "turn.started"  # {"turn", "question"}
STEP_STARTED = "step.started"
STEP_FINISHED = "step.finished"
CLARIFY_REQUESTED = "clarify.requested"
APPROVAL_REQUESTED = "approval.requested"
ANSWER_DELTA = "answer.delta"  # transient: never stored
ANSWER_COMPLETED = "answer.completed"
ERROR = "error"


@dataclass(frozen=True)
class Event:
    seq: int  # 0 for a transient event
    type: str
    payload: dict[str, Any]


class EventBus:
    """In-process fan-out: each subscriber to a conversation gets every event published to it, in order."""

    def __init__(self):
        self._queues: dict[uuid.UUID, set[asyncio.Queue[Event]]] = {}

    def publish(self, conversation_id: uuid.UUID, event: Event) -> None:
        for queue in self._queues.get(conversation_id, ()):
            queue.put_nowait(event)

    def subscribe(self, conversation_id: uuid.UUID) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue()
        self._queues.setdefault(conversation_id, set()).add(queue)
        return queue

    def unsubscribe(
        self, conversation_id: uuid.UUID, queue: asyncio.Queue[Event]
    ) -> None:
        queues = self._queues.get(conversation_id, set())
        queues.discard(queue)
        if not queues:
            self._queues.pop(conversation_id, None)


class TurnEvents:
    """Emits one turn's events for one conversation."""

    def __init__(
        self,
        store: ConversationStore,
        bus: EventBus,
        conversation_id: uuid.UUID,
        turn: int,
    ):
        self.store = store
        self.bus = bus
        self.conversation_id = conversation_id
        self.turn = turn

    async def emit(self, type: str, payload: dict[str, Any]) -> int:
        """Store the event, then publish it. Storing first means a page that replays and then listens misses nothing."""
        seq = await self.store.add_event(self.conversation_id, self.turn, type, payload)
        self.bus.publish(self.conversation_id, Event(seq, type, payload))
        return seq

    async def emit_transient(self, type: str, payload: dict[str, Any]) -> None:
        """Publish without storing, with seq 0. Only for answer.delta: the stored answer.completed replaces it."""
        self.bus.publish(self.conversation_id, Event(0, type, payload))
