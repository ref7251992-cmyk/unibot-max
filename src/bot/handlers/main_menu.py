"""Обработчик нажатий кнопок главного меню (ReplyKeyboardMarkup).

Когда пользователь нажимает кнопку меню, Telegram отправляет текст кнопки
как обычное сообщение. Этот handler ловит такие сообщения и перенаправляет
на соответствующую команду бота.

Маппинг «текст кнопки → команда» задаётся в config.yaml (секция main_menu).
"""

import importlib
import inspect

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from src.config.yaml_config import yaml_config
from src.utils.i18n import Localization
from src.utils.logging import get_logger

router = Router(name="main_menu")
logger = get_logger(__name__)


def _create_menu_filter() -> F:
    """Создать фильтр для текстов кнопок меню.

    Returns:
        Фильтр aiogram, который совпадает с любым текстом кнопки из конфига.
    """
    button_texts = yaml_config.main_menu.get_button_texts()
    return F.text.in_(button_texts)


async def _dispatch_to_command(
    command_name: str,
    message: Message,
    state: FSMContext,
    l10n: Localization,
) -> None:
    """Вызвать handler команды по имени.

    Динамически импортирует модуль handler'а и вызывает функцию cmd_{name}.
    Автоматически определяет параметры функции и передаёт только нужные.

    Args:
        command_name: Имя команды (chatgpt, imagine, balance, и т.д.)
        message: Сообщение от пользователя.
        state: FSM-контекст (передаётся только если handler его принимает).
        l10n: Объект локализации.
    """
    module_path = f"src.bot.handlers.{command_name}"
    func_name = f"cmd_{command_name}"

    try:
        module = importlib.import_module(module_path)
        handler_func = getattr(module, func_name)
    except (ImportError, AttributeError):
        logger.error(
            "Не найден handler для команды '%s' (модуль: %s, функция: %s)",
            command_name,
            module_path,
            func_name,
        )
        return

    # Определяем какие параметры принимает handler и передаём только нужные
    available_kwargs = {
        "message": message,
        "state": state,
        "l10n": l10n,
    }

    sig = inspect.signature(handler_func)
    filtered_kwargs = {
        key: value
        for key, value in available_kwargs.items()
        if key in sig.parameters
    }

    await handler_func(**filtered_kwargs)


if yaml_config.main_menu.enabled and yaml_config.main_menu.buttons:

    @router.message(_create_menu_filter())
    async def handle_menu_button(
        message: Message,
        state: FSMContext,
        l10n: Localization,
    ) -> None:
        """Обработать нажатие кнопки главного меню.

        Находит команду по тексту кнопки и вызывает соответствующий handler.

        Args:
            message: Сообщение с текстом кнопки.
            state: FSM-контекст.
            l10n: Объект локализации.
        """
        if not message.text:
            return

        command = yaml_config.main_menu.get_command_by_text(message.text)
        if command is None:
            logger.warning("Неизвестная кнопка меню: '%s'", message.text)
            return

        logger.debug(
            "Кнопка меню: '%s' → /%s (user_id=%d)",
            message.text,
            command,
            message.from_user.id if message.from_user else 0,
        )

        await _dispatch_to_command(command, message, state, l10n)
