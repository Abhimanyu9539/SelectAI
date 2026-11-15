"""The answer text as Claude writes it, so the page can show it before the whole answer has arrived."""

import jiter


class AnswerTextStreamer:
    """Turns one model call's text deltas into the new text of its JSON "answer" field. Use one per model call.

    jiter reads the JSON that has arrived so far and ends a string that is cut short where it stops, leaving out
    a half-written escape until the rest arrives, so the answer only ever grows.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._sent = 0  # characters of the answer already returned

    def feed(self, text_delta: str) -> str | None:
        """The answer text not yet returned, or None while the text so far has no answer string. Never raises."""
        self._buffer += text_delta
        try:
            parsed = jiter.from_json(
                self._buffer.encode(), partial_mode="trailing-strings"
            )
        except ValueError:  # not JSON (yet); a preview must never fail the turn
            return None
        answer = parsed.get("answer") if isinstance(parsed, dict) else None
        if not isinstance(answer, str):
            return None
        new = answer[self._sent :]
        self._sent = len(answer)
        return new
