"""Conversations in the app database: their status, the messages sent to Claude, and the events shown on the page."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import case, delete, func, null, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from selectai.agent.specs import ChartSpec, chart_problems
from selectai.appdb.models import AgentStep, Conversation, Message, QueryRun, Report, SavedQuery


class ConversationBusy(Exception):
    """The conversation is already running, or someone else resumed it first. The API maps it to 409."""


@dataclass
class ConversationRow:
    id: uuid.UUID
    user_id: uuid.UUID
    connection_id: str
    title: str | None
    status: str
    turn: int
    pending: dict[str, Any] | None
    answer: dict[str, Any] | None
    error: str | None
    search_doc: str
    share_token: str | None  # None while the conversation isn't shared
    overrides: dict[str, Any]  # turn number (as text) -> what the user changed on that answer
    created_at: datetime
    updated_at: datetime


@dataclass
class StoredEvent:
    seq: int
    type: str
    payload: dict[str, Any]


def _row(c: Conversation) -> ConversationRow:
    return ConversationRow(
        **{f.name: getattr(c, f.name) for f in fields(ConversationRow)}
    )


class ConversationStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self.session_factory = session_factory

    async def create(
        self, user_id: uuid.UUID, connection_id: str, question: str
    ) -> uuid.UUID:
        """A running conversation on turn 1. The title is a placeholder until the first answer names it."""
        conversation = Conversation(
            user_id=user_id,
            connection_id=connection_id,
            status="running",
            turn=1,
            title=question[:80],
            search_doc=question,
        )
        async with self.session_factory() as session:
            session.add(conversation)
            await session.commit()
        return conversation.id

    async def begin_turn(self, conversation_id: uuid.UUID, question: str) -> int:
        """Start a follow-up turn and return its number. Raises ConversationBusy unless the last turn ended."""
        async with self.session_factory() as session:
            turn = await session.scalar(
                update(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.status.in_(("answered", "failed")),
                )
                .values(
                    status="running",
                    turn=Conversation.turn + 1,
                    search_doc=Conversation.search_doc + "\n" + question,
                    updated_at=func.now(),
                )
                .returning(Conversation.turn)
            )
            await session.commit()
        if turn is None:
            raise ConversationBusy(conversation_id)
        return turn

    async def append_message(
        self, conversation_id: uuid.UUID, role: str, content: Any
    ) -> None:
        async with self.session_factory() as session:
            position = await session.scalar(
                select(func.coalesce(func.max(Message.position), 0) + 1).where(
                    Message.conversation_id == conversation_id
                )
            )
            session.add(
                Message(
                    conversation_id=conversation_id,
                    position=position,
                    role=role,
                    content=content,
                )
            )
            await session.commit()

    async def load_messages(self, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(Message.role, Message.content)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.position)
            )
        return [{"role": role, "content": content} for role, content in rows]

    async def add_event(
        self, conversation_id: uuid.UUID, turn: int, type: str, payload: dict[str, Any]
    ) -> int:
        """Store an event and return its seq, which counts up from 1 within the conversation."""
        async with self.session_factory() as session:
            seq = await session.scalar(
                select(func.coalesce(func.max(AgentStep.seq), 0) + 1).where(
                    AgentStep.conversation_id == conversation_id
                )
            )
            session.add(
                AgentStep(
                    conversation_id=conversation_id,
                    turn=turn,
                    seq=seq,
                    event_type=type,
                    payload=payload,
                )
            )
            await session.commit()
        return seq

    async def events_after(
        self, conversation_id: uuid.UUID, after_seq: int
    ) -> list[StoredEvent]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(AgentStep.seq, AgentStep.event_type, AgentStep.payload)
                .where(
                    AgentStep.conversation_id == conversation_id,
                    AgentStep.seq > after_seq,
                )
                .order_by(AgentStep.seq)
            )
        return [StoredEvent(seq, type, payload) for seq, type, payload in rows]

    async def turn_answer(self, conversation_id: uuid.UUID, turn: int) -> dict[str, Any] | None:
        """The turn's latest answer.completed payload. None when the turn has no answer."""
        async with self.session_factory() as session:
            return await session.scalar(
                select(AgentStep.payload)
                .where(
                    AgentStep.conversation_id == conversation_id,
                    AgentStep.turn == turn,
                    AgentStep.event_type == "answer.completed",
                )
                .order_by(AgentStep.seq.desc())
                .limit(1)
            )

    async def answered_turns(self, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
        """The answered turns in order, as {"turn", "question", "answer"}. "answer" is the answer.completed payload."""
        async with self.session_factory() as session:
            rows = await session.execute(
                select(AgentStep.turn, AgentStep.event_type, AgentStep.payload)
                .where(
                    AgentStep.conversation_id == conversation_id,
                    AgentStep.event_type.in_(("turn.started", "answer.completed")),
                )
                .order_by(AgentStep.seq)
            )
        questions: dict[int, str] = {}
        answers: dict[int, dict[str, Any]] = {}
        for turn, event_type, payload in rows:
            if event_type == "turn.started":
                questions[turn] = payload["question"]
            else:
                answers[turn] = payload
        return [{"turn": turn, "question": questions[turn], "answer": answer} for turn, answer in answers.items()]

    async def set_override(
        self,
        conversation_id: uuid.UUID,
        turn: int,
        key: Literal["chart", "result_id", "sql", "sql_edited"],
        value: Any,
    ) -> None:
        """Save one thing the user changed on a turn's answer."""
        await self._edit_overrides(conversation_id, turn, lambda o: {**o, key: value})

    async def clear_override(self, conversation_id: uuid.UUID, turn: int, keys: list[str]) -> None:
        """Go back to the answer's own value for these keys."""
        await self._edit_overrides(conversation_id, turn, lambda o: {k: v for k, v in o.items() if k not in keys})

    async def save_sql_edit(
        self, conversation_id: uuid.UUID, turn: int, result_id: str, sql: str, columns: list[str]
    ) -> None:
        """Show an edited query's result on a turn, in one write, so two edits at once don't mix.

        A saved chart that names a column the new result doesn't have goes.
        """

        def edit(o: dict[str, Any]) -> dict[str, Any]:
            chart = o.get("chart")
            if chart is not None and chart_problems(ChartSpec.model_validate(chart), columns):
                o = {k: v for k, v in o.items() if k != "chart"}
            return {**o, "result_id": result_id, "sql": sql, "sql_edited": True}

        await self._edit_overrides(conversation_id, turn, edit)

    async def _edit_overrides(
        self, conversation_id: uuid.UUID, turn: int, edit: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> None:
        """Change one turn's overrides, with the row locked so that edits made at once don't undo each other."""
        async with self.session_factory() as session:
            conversation = await session.get(Conversation, conversation_id, with_for_update=True)
            if conversation is None:  # deleted while this request ran
                return
            changed = edit(conversation.overrides.get(str(turn), {}))
            conversation.overrides = {**conversation.overrides, str(turn): changed}
            await session.commit()

    async def pause(
        self, conversation_id: uuid.UUID, status: str, pending: dict[str, Any]
    ) -> None:
        await self._update(conversation_id, status=status, pending=pending)

    async def take_pending(
        self, conversation_id: uuid.UUID, expected_status: str
    ) -> dict[str, Any] | None:
        """Claim a paused turn: set it running and hand out its pending. None means someone else resumed first."""
        async with self.session_factory() as session:
            # RETURNING gives the new (NULL) pending on PostgreSQL 16, so lock the row and read it first.
            # A second caller waits on the lock, then finds the status changed and gets no row.
            row = (
                await session.execute(
                    select(Conversation.pending)
                    .where(
                        Conversation.id == conversation_id,
                        Conversation.status == expected_status,
                    )
                    .with_for_update()
                )
            ).first()
            if row is None:
                return None
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(status="running", pending=null(), updated_at=func.now())
            )
            await session.commit()
        return row.pending

    async def finish(
        self, conversation_id: uuid.UUID, answer: dict[str, Any], title: str
    ) -> None:
        """Mark the turn answered. Only the first answer names the conversation."""
        await self._update(
            conversation_id,
            status="answered",
            answer=answer,
            title=case((Conversation.turn == 1, title), else_=Conversation.title),
            search_doc=Conversation.search_doc + "\n" + answer["answer"],
        )

    async def fail(self, conversation_id: uuid.UUID, message: str) -> None:
        await self._update(conversation_id, status="failed", error=message)

    async def get(self, conversation_id: uuid.UUID) -> ConversationRow | None:
        async with self.session_factory() as session:
            conversation = await session.get(Conversation, conversation_id)
        return None if conversation is None else _row(conversation)

    async def get_by_share_token(self, token: str) -> ConversationRow | None:
        async with self.session_factory() as session:
            conversation = await session.scalar(select(Conversation).where(Conversation.share_token == token))
        return None if conversation is None else _row(conversation)

    async def set_share_token(self, conversation_id: uuid.UUID, token: str | None) -> None:
        """Turn the share link on, or off with None. A link that is already on keeps its token."""
        change = update(Conversation).where(Conversation.id == conversation_id).values(share_token=token)
        if token is not None:
            change = change.where(Conversation.share_token.is_(None))
        async with self.session_factory() as session:
            await session.execute(change)
            await session.commit()

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        q: str | None,
        connection_id: str | None,
        kind: Literal["charts", "tables", "pinned"] | None = None,
        limit: int = 50,
    ) -> list[ConversationRow]:
        """The user's conversations, newest first. q searches the questions and answers.

        "charts" and "tables" go by the latest answer: one without a chart counts as a table, and no answer yet is
        neither. "pinned" is every conversation with an answer that a report shows.
        """
        query = select(Conversation).where(Conversation.user_id == user_id)
        if connection_id is not None:
            query = query.where(Conversation.connection_id == connection_id)
        if q:
            # The same expression as the GIN index, so the index serves it.
            query = query.where(
                text(
                    "to_tsvector('english', search_doc) @@ plainto_tsquery('english', :q)"
                ).bindparams(q=q)
            )
        if kind == "pinned":
            pinned = select(SavedQuery.source_conversation_id).join(Report, Report.saved_query_id == SavedQuery.id)
            query = query.where(Conversation.id.in_(pinned))
        elif kind is not None:
            # An answer without a chart holds a JSON null, which isn't SQL NULL. Its type is, so read that.
            chart_type = func.coalesce(Conversation.answer["chart", "type"].astext, "table")
            query = query.where(
                Conversation.answer.is_not(null()),
                chart_type == "table" if kind == "tables" else chart_type != "table",
            )
        async with self.session_factory() as session:
            conversations = await session.scalars(
                query.order_by(Conversation.updated_at.desc()).limit(limit)
            )
        return [_row(c) for c in conversations]

    async def delete(self, conversation_id: uuid.UUID) -> None:
        """Delete the conversation. Its messages and events go with it (ON DELETE CASCADE)."""
        async with self.session_factory() as session:
            await session.execute(
                delete(Conversation).where(Conversation.id == conversation_id)
            )
            await session.commit()

    async def fail_stuck_running(self, message: str) -> int:
        """Fail every running conversation. The API calls this at startup, when no turn can still be running."""
        async with self.session_factory() as session:
            result = await session.execute(
                update(Conversation)
                .where(Conversation.status == "running")
                .values(status="failed", error=message, updated_at=func.now())
            )
            await session.commit()
        return result.rowcount

    async def results_for(self, conversation_id: uuid.UUID) -> dict[str, list[str]]:
        """result_id -> column names, for every result this conversation's queries produced."""
        async with self.session_factory() as session:
            rows = await session.execute(
                select(QueryRun.result_id, QueryRun.result_columns).where(
                    QueryRun.conversation_id == conversation_id,
                    QueryRun.result_id.is_not(None),
                )
            )
        return {
            str(result_id): [c["name"] for c in columns] for result_id, columns in rows
        }

    async def tables_used(self, conversation_id: uuid.UUID) -> set[str]:
        """Every table read by this conversation's queries that ran and produced a result."""
        async with self.session_factory() as session:
            runs = await session.scalars(
                select(QueryRun.tables).where(
                    QueryRun.conversation_id == conversation_id,
                    QueryRun.status == "ok",
                    QueryRun.result_id.is_not(None),
                )
            )
        return {table for tables in runs for table in tables}

    async def query_details(self, result_id: str) -> dict[str, Any] | None:
        """The query behind a result, for the answer card. None when no query_runs row has that result_id."""
        try:
            run_result_id = uuid.UUID(result_id)
        except ValueError:
            return None
        async with self.session_factory() as session:
            run = await session.scalar(
                select(QueryRun).where(QueryRun.result_id == run_result_id)
            )
        if run is None:
            return None
        return {
            "sql": run.sql,
            "rows_scanned_estimate": run.rows_scanned_estimate,
            "rows_returned": run.rows_returned,
            "truncated": run.truncated,
            "duration_s": run.duration_s,
        }

    async def _update(self, conversation_id: uuid.UUID, **values: Any) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(**values, updated_at=func.now())
            )
            await session.commit()
