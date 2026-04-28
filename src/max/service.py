"""Application-слой для обработки входящих событий MAX."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from src.config.yaml_config import yaml_config
from src.max.adapter import parse_max_update
from src.providers.ai.base import GenerationType
from src.utils.logging import get_logger

if TYPE_CHECKING:
    from src.services.ai_service import AIService

logger = get_logger(__name__)

MAX_START_MESSAGE = (
    "👋 Привет! Я бот для AI-генерации.\n\n"
    "📋 Доступные команды:\n\n"
    "💬 /chatgpt — диалог с нейросетью\n"
    "🎨 /imagine — генерация изображений\n"
    "✏️ /edit_image — редактирование изображений\n"
    "📦 /generate — описание товара для маркетплейса\n"
    "🎙️ /transcribe — расшифровка аудио/видео\n"
    "🎭 /face_swap — замена лица на фото\n"
    "🗑️ /clear — очистить историю диалога\n"
    "💰 /balance — проверить баланс\n"
    "⚙️ /settings — настройки\n"
    "❓ /help — помощь\n\n"
    "💡 Начните с команды /chatgpt или /imagine!"
)


@dataclass(slots=True, frozen=True)
class MaxMenuButton:
    """Кнопка inline-меню в MAX."""

    text: str
    payload: str
    button_type: str = "message"


class MaxSender(Protocol):
    """Контракт отправки сообщений в MAX."""

    async def send_text(
        self,
        chat_id: int,
        text: str,
        inline_buttons: list[list[MaxMenuButton]] | None = None,
    ) -> None:
        """Отправить текст в чат."""


class MaxBotService:
    """Сервис сценариев MVP для канала MAX."""

    def __init__(
        self,
        sender: MaxSender,
        ai_service: AIService,
        default_model_key: str | None = None,
        support_contact: str = "",
    ) -> None:
        self._sender = sender
        self._ai_service = ai_service
        self._default_model_key = default_model_key
        self._support_contact = support_contact
        self._selected_model_by_chat: dict[int, str] = {}
        self._menu_text_to_command = {
            button.text.casefold(): button.command
            for button in yaml_config.main_menu.buttons
        }

    async def handle_update(self, update_data: dict[str, object]) -> None:
        """Обработать сырое входящее событие MAX."""
        parsed = parse_max_update(update_data)
        if parsed is None:
            logger.warning("MAX update пропущен: неподдерживаемый формат")
            return

        logger.info(
            "MAX update распознан: type=%s, chat_id=%s, has_text=%s",
            parsed.update_type,
            parsed.chat_id,
            bool(parsed.text),
        )

        if parsed.update_type == "bot_started":
            await self._handle_start(parsed.chat_id, parsed.payload)
            return

        if parsed.update_type == "message_created":
            await self._handle_message(parsed.chat_id, parsed.text)

    async def _handle_start(self, chat_id: int, payload: str | None) -> None:
        """Обработать старт бота пользователем."""
        message = MAX_START_MESSAGE
        if payload:
            message += f"\n\nПараметр запуска: {payload}"
        await self._sender.send_text(
            chat_id,
            message,
            inline_buttons=self._build_main_menu_buttons(),
        )

    async def _handle_message(self, chat_id: int, text: str | None) -> None:
        """Обработать входящее текстовое сообщение."""
        if not text:
            logger.info("MAX message пропущен: пустой текст, chat_id=%s", chat_id)
            return

        normalized = text.strip()
        if not normalized:
            logger.info("MAX message пропущен: текст из пробелов, chat_id=%s", chat_id)
            return

        # MAX-кнопки иногда отправляют текст кнопки, а не payload-команду.
        # Поэтому поддерживаем и slash-команды, и текстовые алиасы меню.
        command = self._resolve_command_name(normalized)
        if command in {"start"}:
            await self._handle_start(chat_id, payload=None)
            return
        if command in {"help"}:
            await self._sender.send_text(
                chat_id,
                self._build_help_message(),
                inline_buttons=self._build_main_menu_buttons(),
            )
            return
        if command in {"menu"}:
            await self._sender.send_text(
                chat_id,
                "Главное меню:",
                inline_buttons=self._build_main_menu_buttons(),
            )
            return
        if command in {"models", "chatgpt"}:
            await self._send_models_menu(chat_id)
            return
        if command in {"model"}:
            await self._handle_set_model_command(chat_id, normalized)
            return
        if command in {
            "imagine",
            "edit_image",
            "generate",
            "transcribe",
            "face_swap",
            "balance",
            "settings",
            "clear",
        }:
            await self._sender.send_text(
                chat_id,
                self._build_not_implemented_message(command),
                inline_buttons=self._build_main_menu_buttons(),
            )
            return

        model_button_prefix = "модель:"
        if normalized.casefold().startswith(model_button_prefix):
            model_key = normalized.split(":", maxsplit=1)[1].strip()
            await self._handle_set_model_command(chat_id, f"/model {model_key}")
            return

        model_key = self._resolve_chat_model(chat_id)
        if model_key is None:
            await self._sender.send_text(
                chat_id,
                "Сейчас нет доступных chat-моделей. Проверьте AI ключи в настройках.",
                inline_buttons=self._build_main_menu_buttons(),
            )
            return

        try:
            result = await self._ai_service.generate(
                model_key=model_key,
                prompt=normalized,
            )
        except Exception:
            logger.exception("Ошибка AI-генерации для MAX")
            await self._sender.send_text(
                chat_id,
                "Не получилось получить ответ от AI. Попробуй ещё раз чуть позже.",
                inline_buttons=self._build_main_menu_buttons(),
            )
            return

        content = result.content
        if isinstance(content, str) and content.strip():
            await self._sender.send_text(
                chat_id,
                content,
                inline_buttons=self._build_main_menu_buttons(),
            )
            return

        await self._sender.send_text(
            chat_id,
            "AI вернул пустой ответ. Попробуй переформулировать запрос.",
            inline_buttons=self._build_main_menu_buttons(),
        )

    async def _send_models_menu(self, chat_id: int) -> None:
        """Показать список доступных chat-моделей и кнопки выбора."""
        chat_models = self._get_chat_models()
        if not chat_models:
            await self._sender.send_text(
                chat_id,
                "Сейчас нет доступных chat-моделей. Проверьте AI ключи в настройках.",
            )
            return

        current_model = self._resolve_chat_model(chat_id)
        model_lines = [
            f"- `{key}`" + (" (текущая)" if key == current_model else "")
            for key in chat_models
        ]
        text = (
            "Выбор модели AI:\n"
            + "\n".join(model_lines)
            + "\n\nНажми кнопку или отправь: /model <key>"
        )
        await self._sender.send_text(
            chat_id,
            text,
            inline_buttons=self._build_models_buttons(chat_models),
        )

    async def _handle_set_model_command(self, chat_id: int, message_text: str) -> None:
        """Установить модель командой /model <key>."""
        parts = message_text.split(maxsplit=1)
        if len(parts) < 2:
            await self._sender.send_text(chat_id, "Укажи модель: /model <key>")
            return

        model_key = parts[1].strip()
        chat_models = self._get_chat_models()
        if model_key not in chat_models:
            await self._sender.send_text(
                chat_id,
                "Такой модели нет. Нажми /models для списка доступных.",
            )
            return

        self._selected_model_by_chat[chat_id] = model_key
        await self._sender.send_text(
            chat_id,
            (
                f"Модель выбрана: {model_key}\n"
                "Теперь просто пиши сообщение, и я отвечу этой моделью."
            ),
            inline_buttons=self._build_main_menu_buttons(),
        )

    def _resolve_command_name(self, text: str) -> str | None:
        """Определить команду из slash-ввода или текста кнопки."""
        normalized = text.strip()
        if not normalized:
            return None

        lower = normalized.casefold()
        if lower in self._menu_text_to_command:
            return self._menu_text_to_command[lower]

        token = lower.split(maxsplit=1)[0]
        if token.startswith("/"):
            return token[1:]

        aliases = {
            "меню": "menu",
            "выбрать модель": "chatgpt",
            "помощь": "help",
        }
        return aliases.get(lower)

    def _get_chat_models(self) -> dict[str, object]:
        """Получить только chat-модели из доступных AI-моделей."""
        available_models = self._ai_service.get_available_models()
        return {
            key: model
            for key, model in available_models.items()
            if model.generation_type == GenerationType.CHAT
        }

    def _resolve_chat_model(self, chat_id: int) -> str | None:
        """Выбрать chat-модель для MVP-ответа."""
        chat_models = self._get_chat_models()
        if not chat_models:
            return None

        selected = self._selected_model_by_chat.get(chat_id)
        if selected in chat_models:
            return selected

        if self._default_model_key and self._default_model_key in chat_models:
            return self._default_model_key

        return next(iter(chat_models.keys()))

    def _build_help_message(self) -> str:
        """Сформировать справку для пользователя MAX."""
        message = (
            "Команды в MAX:\n"
            "/start, /chatgpt, /models, /model <key>, /help\n"
            "Кнопками меню можно вызывать те же команды."
        )
        if self._support_contact:
            message += f"\nПоддержка: {self._support_contact}"
        return message

    def _build_not_implemented_message(self, command: str) -> str:
        """Сообщение для команд, которые пока не перенесены в MAX."""
        command_map = {
            "imagine": "/imagine",
            "edit_image": "/edit_image",
            "generate": "/generate",
            "transcribe": "/transcribe",
            "face_swap": "/face_swap",
            "balance": "/balance",
            "settings": "/settings",
            "clear": "/clear",
        }
        command_text = command_map.get(command, f"/{command}")
        return (
            f"Команда {command_text} пока в разработке для MAX.\n"
            "Сейчас полностью работает текстовый AI-режим: /chatgpt и выбор модели."
        )

    def _build_main_menu_buttons(self) -> list[list[MaxMenuButton]]:
        """Собрать inline-меню в стиле Telegram main menu."""
        config = yaml_config.main_menu
        if not (config.enabled and config.buttons):
            return [
                [MaxMenuButton(text="📝 Выбрать модель", payload="/chatgpt")],
                [MaxMenuButton(text="❓ Помощь", payload="/help")],
            ]

        buttons: list[list[MaxMenuButton]] = []
        row: list[MaxMenuButton] = []
        columns = max(1, config.columns)
        for item in config.buttons:
            row.append(MaxMenuButton(text=item.text, payload=f"/{item.command}"))
            if len(row) >= columns:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        return buttons

    @staticmethod
    def _build_models_buttons(chat_models: dict[str, object]) -> list[list[MaxMenuButton]]:
        """Собрать inline-кнопки выбора модели."""
        buttons: list[list[MaxMenuButton]] = []
        for model_key in chat_models:
            buttons.append(
                [
                    MaxMenuButton(
                        text=f"Модель: {model_key}",
                        payload=f"/model {model_key}",
                    )
                ]
            )
        return buttons
