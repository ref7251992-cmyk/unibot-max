"""Постоянное меню (ReplyKeyboardMarkup).

Создаёт клавиатуру с кнопками под полем ввода сообщения.
Кнопки определяются в секции main_menu конфига (config.yaml).

Поведение в Telegram:
- is_persistent=True — клавиатура не исчезает, показывает иконку
  для сворачивания/разворачивания справа от поля ввода
- resize_keyboard=True — компактный размер кнопок
- При наборе текста клавиатура автоматически сворачивается
"""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from src.config.yaml_config import MainMenuConfig
from src.utils.logging import get_logger

logger = get_logger(__name__)


def create_main_menu_keyboard(config: MainMenuConfig) -> ReplyKeyboardMarkup:
    """Создать постоянную клавиатуру главного меню.

    Раскладывает кнопки в строки по config.columns штук.

    Args:
        config: Конфигурация меню из config.yaml (main_menu).

    Returns:
        ReplyKeyboardMarkup с кнопками действий.
    """
    rows: list[list[KeyboardButton]] = []
    current_row: list[KeyboardButton] = []

    for button_config in config.buttons:
        current_row.append(KeyboardButton(text=button_config.text))

        if len(current_row) >= config.columns:
            rows.append(current_row)
            current_row = []

    # Последний неполный ряд
    if current_row:
        rows.append(current_row)

    logger.debug(
        "Создана клавиатура главного меню: %d кнопок, %d строк",
        len(config.buttons),
        len(rows),
    )

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=True,
    )
