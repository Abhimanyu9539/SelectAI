"""EventBus and TurnEvents, in process."""

import uuid

from selectai.agent.events import Event, EventBus, TurnEvents

CID = uuid.uuid4()
EVENTS = [Event(seq, "step.started", {"n": seq}) for seq in (1, 2, 3)]


def drain(queue) -> list[Event]:
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    return events


def test_a_subscriber_gets_published_events_in_order():
    bus = EventBus()
    queue = bus.subscribe(CID)
    for event in EVENTS:
        bus.publish(CID, event)
    assert drain(queue) == EVENTS


def test_two_subscribers_both_get_them():
    bus = EventBus()
    first, second = bus.subscribe(CID), bus.subscribe(CID)
    for event in EVENTS:
        bus.publish(CID, event)
    assert drain(first) == drain(second) == EVENTS


def test_nothing_arrives_after_unsubscribe():
    bus = EventBus()
    queue = bus.subscribe(CID)
    bus.publish(CID, EVENTS[0])
    bus.unsubscribe(CID, queue)
    bus.publish(CID, EVENTS[1])
    assert drain(queue) == [EVENTS[0]]


def test_another_conversations_events_dont_arrive():
    bus = EventBus()
    queue = bus.subscribe(CID)
    bus.publish(uuid.uuid4(), EVENTS[0])
    assert drain(queue) == []


class FakeStore:
    def __init__(self):
        self.events = []

    async def add_event(self, conversation_id, turn, type, payload):
        self.events.append((conversation_id, turn, type, payload))
        return len(self.events)


async def test_emit_stores_the_event_and_publishes_it_with_the_stored_seq():
    store, bus = FakeStore(), EventBus()
    queue = bus.subscribe(CID)
    events = TurnEvents(store, bus, CID, 2)

    seq = await events.emit("turn.started", {"turn": 2, "question": "And today?"})

    assert seq == 1
    assert store.events == [
        (CID, 2, "turn.started", {"turn": 2, "question": "And today?"})
    ]
    assert drain(queue) == [
        Event(1, "turn.started", {"turn": 2, "question": "And today?"})
    ]


async def test_emit_transient_publishes_seq_0_and_stores_nothing():
    store, bus = FakeStore(), EventBus()
    queue = bus.subscribe(CID)

    await TurnEvents(store, bus, CID, 1).emit_transient(
        "answer.delta", {"text": "Mill 3"}
    )

    assert store.events == []
    assert drain(queue) == [Event(0, "answer.delta", {"text": "Mill 3"})]
