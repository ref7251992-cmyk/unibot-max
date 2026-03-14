"""FSM состояния для команды /generate — генерация описаний товаров.

Управляет процессом создания описания для карточки товара:
1. Ввод названия и характеристик товара
2. Генерация описания через AI
"""

from aiogram.fsm.state import State, StatesGroup


class GenerateStates(StatesGroup):
    """Состояния FSM для команды /generate.

    Поток работы:
    1. /generate → просим ввести товар → waiting_for_product_info
    2. Пользователь описывает товар → генерируем описание → отправляем → выход
    """

    waiting_for_product_info = State()
