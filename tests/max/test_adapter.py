"""Тесты адаптера входящих событий MAX."""

from src.max.adapter import parse_max_update


def test_parse_bot_started_update() -> None:
    """Проверить парсинг события bot_started."""
    raw = {
        "update_type": "bot_started",
        "chat_id": 12345,
        "payload": "ref_user_1",
        "user": {
            "user_id": 777,
            "name": "Иван",
            "username": "ivan",
        },
    }
    parsed = parse_max_update(raw)

    assert parsed is not None
    assert parsed.update_type == "bot_started"
    assert parsed.chat_id == 12345
    assert parsed.payload == "ref_user_1"
    assert parsed.user is not None
    assert parsed.user.user_id == 777


def test_parse_message_created_with_message_object() -> None:
    """Проверить парсинг текста из вложенного message."""
    raw = {
        "update_type": "message_created",
        "chat_id": 123,
        "message": {"text": "Привет"},
    }
    parsed = parse_max_update(raw)

    assert parsed is not None
    assert parsed.update_type == "message_created"
    assert parsed.text == "Привет"


def test_parse_message_created_with_top_level_text() -> None:
    """Проверить fallback-парсинг текста из верхнего уровня."""
    raw = {
        "update_type": "message_created",
        "chat_id": 123,
        "text": "Привет из top-level",
    }
    parsed = parse_max_update(raw)

    assert parsed is not None
    assert parsed.text == "Привет из top-level"


def test_parse_message_created_from_docs_payload_shape() -> None:
    """Проверить парсинг chat_id/text/user из payload по документации MAX."""
    raw = {
        "update_type": "message_created",
        "timestamp": 1712345678000,
        "message": {
            "sender": {
                "user_id": 555666,
                "first_name": "Алексей",
                "last_name": "Смирнов",
                "username": "alexey_s",
            },
            "recipient": {
                "chat_id": 9876543,
                "chat_type": "chat",
            },
            "body": {
                "mid": "mid.abcdef123",
                "text": "Сообщение из MAX",
            },
        },
    }
    parsed = parse_max_update(raw)

    assert parsed is not None
    assert parsed.chat_id == 9876543
    assert parsed.text == "Сообщение из MAX"
    assert parsed.user is not None
    assert parsed.user.user_id == 555666
    assert parsed.user.name == "Алексей Смирнов"


def test_parse_update_returns_none_for_unsupported_type() -> None:
    """Проверить игнор неподдерживаемых событий."""
    raw = {"update_type": "message_deleted", "chat_id": 1}
    assert parse_max_update(raw) is None


def test_parse_update_returns_none_without_chat_id() -> None:
    """Проверить, что без chat_id update отбрасывается."""
    raw = {"update_type": "message_created", "text": "hello"}
    assert parse_max_update(raw) is None
