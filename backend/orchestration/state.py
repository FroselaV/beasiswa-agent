"""Penyimpan sesi percakapan (in-memory)."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class Session:
    session_id: str
    messages: list[str] = field(default_factory=list)

    def remember(self, message: str, *, max_items: int = 20) -> None:
        self.messages.append(message)
        if len(self.messages) > max_items:
            del self.messages[:-max_items]


class SessionStore:
    """Sesi disimpan di memori proses; cukup untuk demo single-user."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def get_or_create(self, session_id: str | None = None) -> Session:
        if session_id and session_id in self._sessions:
            return self._sessions[session_id]
        baru = Session(session_id=session_id or f"sess-{uuid4().hex[:8]}")
        self._sessions[baru.session_id] = baru
        return baru

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def reset(self) -> None:
        self._sessions.clear()
