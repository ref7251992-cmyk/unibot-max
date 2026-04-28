"""Тесты application-сервиса MAX."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.max.service import MaxBotService
from src.providers.ai.base import GenerationType


@pytest.fixture
def sender() -> AsyncMock:
    """Мок отправщика сообщений в MAX."""
    mock_sender = AsyncMock()
    mock_sender.send_text = AsyncMock()
    return mock_sender


@pytest.fixture
def ai_service() -> MagicMock:
    """Мок AI-сервиса."""
    service = MagicMock()
    service.get_available_models.return_value = {
        "gpt-4o": SimpleNamespace(generation_type=GenerationType.CHAT)
    }
    service.generate = AsyncMock(return_value=SimpleNamespace(content="AI-ответ"))
    return service


@pytest.mark.asyncio
async def test_handle_bot_started_sends_welcome(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить отправку приветствия при bot_started."""
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "bot_started",
            "chat_id": 100,
            "payload": "promo42",
        }
    )

    sender.send_text.assert_called_once()
    args = sender.send_text.call_args.args
    kwargs = sender.send_text.call_args.kwargs
    assert args[0] == 100
    assert "Параметр запуска: promo42" in args[1]
    assert "inline_buttons" in kwargs


@pytest.mark.asyncio
async def test_handle_help_command_returns_help(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить обработку /help."""
    service = MaxBotService(
        sender=sender,
        ai_service=ai_service,
        support_contact="@support_team",
    )

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 200,
            "text": "/help",
        }
    )

    sender.send_text.assert_called_once()
    message = sender.send_text.call_args.args[1]
    assert "inline_buttons" in sender.send_text.call_args.kwargs
    assert "Поддержка: @support_team" in message


@pytest.mark.asyncio
async def test_handle_regular_message_uses_ai(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить, что обычное сообщение уходит в AI."""
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 300,
            "text": "Привет, как дела?",
        }
    )

    ai_service.generate.assert_awaited_once_with(
        model_key="gpt-4o",
        prompt="Привет, как дела?",
    )
    sender.send_text.assert_called_once()
    assert sender.send_text.call_args.args[0] == 300
    assert sender.send_text.call_args.args[1] == "AI-ответ"
    assert "inline_buttons" in sender.send_text.call_args.kwargs


@pytest.mark.asyncio
async def test_handle_regular_message_without_models(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить graceful fallback, если chat-моделей нет."""
    ai_service.get_available_models.return_value = {}
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 400,
            "text": "Тест",
        }
    )

    ai_service.generate.assert_not_called()
    sender.send_text.assert_called_once()
    assert "нет доступных chat-моделей" in sender.send_text.call_args.args[1]


@pytest.mark.asyncio
async def test_models_command_shows_keyboard(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить, что /models отдаёт список и кнопки выбора."""
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 500,
            "text": "/models",
        }
    )

    sender.send_text.assert_called_once()
    kwargs = sender.send_text.call_args.kwargs
    assert "inline_buttons" in kwargs
    assert kwargs["inline_buttons"]
    assert "Выбор модели AI" in sender.send_text.call_args.args[1]


@pytest.mark.asyncio
async def test_model_command_sets_selected_model(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить, что /model меняет модель для конкретного чата."""
    ai_service.get_available_models.return_value = {
        "gpt-4o": SimpleNamespace(generation_type=GenerationType.CHAT),
        "gpt-5-nano": SimpleNamespace(generation_type=GenerationType.CHAT),
    }
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 600,
            "text": "/model gpt-5-nano",
        }
    )
    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 600,
            "text": "Привет",
        }
    )

    ai_service.generate.assert_awaited_once_with(
        model_key="gpt-5-nano",
        prompt="Привет",
    )


@pytest.mark.asyncio
async def test_menu_button_text_routes_to_command(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить, что текст кнопки меню не уходит в AI."""
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 700,
            "text": "📝 Выбрать модель",
        }
    )

    ai_service.generate.assert_not_called()
    sender.send_text.assert_called_once()
    assert "Выбор модели AI" in sender.send_text.call_args.args[1]


@pytest.mark.asyncio
async def test_unsupported_command_returns_stub_not_ai(
    sender: AsyncMock, ai_service: MagicMock
) -> None:
    """Проверить, что /imagine обрабатывается как команда, а не как prompt."""
    service = MaxBotService(sender=sender, ai_service=ai_service)

    await service.handle_update(
        {
            "update_type": "message_created",
            "chat_id": 800,
            "text": "/imagine",
        }
    )

    ai_service.generate.assert_not_called()
    sender.send_text.assert_called_once()
    assert "пока в разработке для MAX" in sender.send_text.call_args.args[1]
