"""Reply-клавиатуры для Telegram-бота.

Reply-клавиатуры (ReplyKeyboardMarkup) отображаются под полем ввода
и позволяют быстро выбрать действие одним нажатием.

Структура:
- main_menu.py — постоянное меню с кнопками действий
"""

from src.bot.keyboards.reply.main_menu import create_main_menu_keyboard

__all__ = [
    "create_main_menu_keyboard",
]
