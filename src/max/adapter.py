"""Адаптер входящих webhook событий MAX."""

from __future__ import annotations

from typing import Any

from src.max.types import MaxIncomingUpdate, MaxUpdateType, MaxUser


def _to_int(value: object) -> int | None:
    """Безопасно преобразовать значение в int."""
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _extract_chat_id(update_data: dict[str, Any]) -> int | None:
    """Извлечь chat_id из разных форматов webhook от MAX."""
    chat_id = _to_int(update_data.get("chat_id"))
    if chat_id is not None:
        return chat_id

    message_obj = update_data.get("message")
    if not isinstance(message_obj, dict):
        return None

    recipient_obj = message_obj.get("recipient")
    if not isinstance(recipient_obj, dict):
        return None

    return _to_int(recipient_obj.get("chat_id"))


def _extract_text(update_data: dict[str, Any]) -> str | None:
    """Извлечь текст сообщения из верхнего уровня или вложенного body."""
    message_obj = update_data.get("message")
    if isinstance(message_obj, dict):
        raw_message_text = message_obj.get("text")
        if isinstance(raw_message_text, str):
            return raw_message_text

        body_obj = message_obj.get("body")
        if isinstance(body_obj, dict):
            raw_body_text = body_obj.get("text")
            if isinstance(raw_body_text, str):
                return raw_body_text

    raw_text = update_data.get("text")
    if isinstance(raw_text, str):
        return raw_text

    return None


def _extract_user(update_data: dict[str, Any]) -> MaxUser | None:
    """Извлечь пользователя из top-level user или message.sender."""
    raw_user = update_data.get("user")
    if not isinstance(raw_user, dict):
        message_obj = update_data.get("message")
        if isinstance(message_obj, dict):
            sender_obj = message_obj.get("sender")
            if isinstance(sender_obj, dict):
                raw_user = sender_obj

    if not isinstance(raw_user, dict):
        return None

    user_id = _to_int(raw_user.get("user_id"))
    if user_id is None:
        return None

    raw_name = raw_user.get("name")
    if not isinstance(raw_name, str):
        first_name = raw_user.get("first_name")
        last_name = raw_user.get("last_name")
        if isinstance(first_name, str):
            # Склеиваем имя и фамилию, потому что MAX часто шлёт их раздельно.
            full_name_parts = [first_name]
            if isinstance(last_name, str) and last_name.strip():
                full_name_parts.append(last_name)
            raw_name = " ".join(full_name_parts)
        else:
            raw_name = None

    raw_username = raw_user.get("username")
    return MaxUser(
        user_id=user_id,
        name=raw_name if isinstance(raw_name, str) else None,
        username=raw_username if isinstance(raw_username, str) else None,
    )


def parse_max_update(update_data: dict[str, Any]) -> MaxIncomingUpdate | None:
    """Преобразовать сырые данные MAX в нормализованный update.

    Поддерживаем только MVP-события:
    - bot_started
    - message_created
    """
    raw_update_type = update_data.get("update_type")
    if not isinstance(raw_update_type, str):
        return None
    if raw_update_type not in {"bot_started", "message_created"}:
        return None
    update_type: MaxUpdateType = (
        "bot_started" if raw_update_type == "bot_started" else "message_created"
    )

    chat_id = _extract_chat_id(update_data)
    if chat_id is None:
        return None

    user = _extract_user(update_data)

    raw_payload = update_data.get("payload")
    payload = raw_payload if isinstance(raw_payload, str) else None

    text = _extract_text(update_data)

    return MaxIncomingUpdate(
        update_type=update_type,
        chat_id=chat_id,
        user=user,
        text=text,
        payload=payload,
    )
