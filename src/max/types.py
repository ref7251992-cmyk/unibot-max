"""Типы данных для входящих событий MAX."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MaxUpdateType = Literal["bot_started", "message_created"]


@dataclass(slots=True, frozen=True)
class MaxUser:
    """Пользователь из входящего update MAX."""

    user_id: int
    name: str | None = None
    username: str | None = None


@dataclass(slots=True, frozen=True)
class MaxIncomingUpdate:
    """Нормализованный update MAX для внутренней обработки."""

    update_type: MaxUpdateType
    chat_id: int
    user: MaxUser | None = None
    text: str | None = None
    payload: str | None = None
