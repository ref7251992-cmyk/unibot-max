"""FSM состояния для команды /face_swap — замена лица на изображении.

Двухшаговый процесс:
1. Пользователь отправляет целевое фото (на нём будет заменено лицо)
2. Пользователь отправляет фото с лицом-источником
"""

from aiogram.fsm.state import State, StatesGroup


class FaceSwapStates(StatesGroup):
    """Состояния FSM для команды /face_swap.

    Поток работы:
    1. /face_swap → просим целевое фото → waiting_for_target_image
    2. Целевое фото → просим лицо → waiting_for_source_face
    3. Пользователь отправляет лицо → генерируем → отправляем → выход
    """

    waiting_for_target_image = State()
    waiting_for_source_face = State()
