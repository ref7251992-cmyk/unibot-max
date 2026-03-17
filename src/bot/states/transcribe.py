"""FSM состояния для команды /transcribe — расшифровка аудио/видео.

Управляет процессом транскрибации:
1. Пользователь вызывает /transcribe
2. Бот просит отправить аудио/видео
3. Пользователь отправляет файл → бот расшифровывает → отправляет текст
"""

from aiogram.fsm.state import State, StatesGroup


class TranscribeStates(StatesGroup):
    """Состояния FSM для команды /transcribe.

    Поток работы:
    1. /transcribe → просим отправить файл → waiting_for_audio
    2. Пользователь отправляет аудио/видео → расшифровываем → отправляем → выход
    """

    waiting_for_audio = State()
