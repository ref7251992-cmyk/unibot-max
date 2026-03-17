"""Обработчик команды /transcribe — расшифровка аудио/видео в текст.

Принимает голосовые сообщения, аудиофайлы, видео, видеокружки
и документы с audio/video MIME-type. Отправляет в модель с поддержкой
аудио (Gemini) через Chat Completions с input_audio.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, BufferedInputFile, Message
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.states import TranscribeStates
from src.db.base import DatabaseSession
from src.services.ai_service import AIService, create_ai_service
from src.services.generation import TranscriptionService
from src.utils import send_long_message
from src.utils.i18n import Localization
from src.utils.logging import get_logger

COMMAND = BotCommand(command="transcribe", description="🎙️ Расшифровка аудио/видео")

router = Router(name="transcribe")
fsm_router = Router(name="transcribe_fsm")
logger = get_logger(__name__)

TELEGRAM_DOWNLOAD_LIMIT_BYTES = 20 * 1024 * 1024

AUDIO_VIDEO_MIME_PREFIXES = ("audio/", "video/")

TELEGRAM_TEXT_LIMIT = 4096

# MIME-type → формат аудио для RouterAI input_audio
_MIME_TO_FORMAT: dict[str, str] = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/flac": "flac",
    "audio/aac": "aac",
    "audio/aiff": "aiff",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


def _get_first_stt_model() -> str | None:
    """Найти первую доступную STT-модель в конфигурации."""
    ai_service = create_ai_service()
    for key, config in ai_service.get_available_models().items():
        if config.generation_type == "stt":
            return key
    return None


async def _download_telegram_file(bot: Bot, file_id: str) -> bytes | None:
    """Скачать файл из Telegram по file_id.

    Args:
        bot: Экземпляр бота.
        file_id: ID файла в Telegram.

    Returns:
        Байты файла или None если скачивание не удалось.
    """
    file = await bot.get_file(file_id)
    if not file.file_path:
        return None

    data = await bot.download_file(file.file_path)
    if not data:
        return None

    return data.read()


def _extract_file_info(
    message: Message,
) -> tuple[str, int | None, str] | None:
    """Извлечь file_id, размер и формат аудио из сообщения.

    Поддерживает: voice, audio, video, video_note,
    document (с audio/video MIME-type).

    Returns:
        Кортеж (file_id, file_size, audio_format) или None.
    """
    if message.voice:
        return message.voice.file_id, message.voice.file_size, "ogg"
    if message.audio:
        fmt = _mime_to_format(message.audio.mime_type)
        return message.audio.file_id, message.audio.file_size, fmt
    if message.video:
        fmt = _mime_to_format(message.video.mime_type)
        return message.video.file_id, message.video.file_size, fmt
    if message.video_note:
        return message.video_note.file_id, message.video_note.file_size, "mp4"
    if (
        message.document
        and message.document.mime_type
        and message.document.mime_type.startswith(AUDIO_VIDEO_MIME_PREFIXES)
    ):
        fmt = _mime_to_format(message.document.mime_type)
        return message.document.file_id, message.document.file_size, fmt
    return None


def _mime_to_format(mime_type: str | None) -> str:
    """Преобразовать MIME-type в формат аудио для RouterAI."""
    if mime_type:
        return _MIME_TO_FORMAT.get(mime_type, "ogg")
    return "ogg"


@router.message(Command(COMMAND))
async def cmd_transcribe(
    message: Message,
    state: FSMContext,
    l10n: Localization,
) -> None:
    """Обработать команду /transcribe — начать процесс транскрибации."""
    if not message.from_user:
        return

    model_key = _get_first_stt_model()
    if not model_key:
        await message.answer(l10n.get("transcribe_no_model"))
        return

    await state.update_data(model_key=model_key)
    await state.set_state(TranscribeStates.waiting_for_audio)

    await message.answer(l10n.get("transcribe_send_audio"))

    logger.info("Пользователь %d начал /transcribe", message.from_user.id)


@fsm_router.message(
    TranscribeStates.waiting_for_audio,
    F.voice | F.audio | F.video | F.video_note,
)
async def handle_media(
    message: Message,
    state: FSMContext,
    bot: Bot,
    l10n: Localization,
    ai_service: AIService | None = None,
    session_factory: Callable[
        [], AbstractAsyncContextManager[AsyncSession]
    ] = DatabaseSession,
) -> None:
    """Обработать аудио/видео файлы из Telegram."""
    await _process_transcription(message, state, bot, l10n, ai_service, session_factory)


@fsm_router.message(
    TranscribeStates.waiting_for_audio,
    F.document,
)
async def handle_document(
    message: Message,
    state: FSMContext,
    bot: Bot,
    l10n: Localization,
    ai_service: AIService | None = None,
    session_factory: Callable[
        [], AbstractAsyncContextManager[AsyncSession]
    ] = DatabaseSession,
) -> None:
    """Обработать документы с audio/video MIME-type."""
    if not message.document or not message.document.mime_type:
        await message.answer(l10n.get("transcribe_unsupported_format"))
        return

    if not message.document.mime_type.startswith(AUDIO_VIDEO_MIME_PREFIXES):
        await message.answer(l10n.get("transcribe_unsupported_format"))
        return

    await _process_transcription(message, state, bot, l10n, ai_service, session_factory)


async def _process_transcription(
    message: Message,
    state: FSMContext,
    bot: Bot,
    l10n: Localization,
    ai_service: AIService | None,
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
) -> None:
    """Общая логика скачивания и транскрибации файла."""
    if not message.from_user:
        return

    file_info = _extract_file_info(message)
    if not file_info:
        await message.answer(l10n.get("transcribe_unsupported_format"))
        return

    file_id, file_size, audio_format = file_info

    if file_size and file_size > TELEGRAM_DOWNLOAD_LIMIT_BYTES:
        await message.answer(l10n.get("transcribe_file_too_large"))
        return

    state_data = await state.get_data()
    model_key = state_data.get("model_key")

    if not model_key:
        await message.answer(l10n.get("transcribe_no_model"))
        return

    processing_msg = await message.answer(l10n.get("transcribe_processing"))

    audio_data = await _download_telegram_file(bot, file_id)
    if not audio_data:
        await processing_msg.edit_text(l10n.get("transcription_error"))
        return

    async with session_factory() as session:
        service = TranscriptionService(session, ai_service=ai_service)

        result = await service.execute(
            telegram_user_id=message.from_user.id,
            model_key=model_key,
            processing_msg=processing_msg,
            l10n=l10n,
            audio_data=audio_data,
            audio_format=audio_format,
        )

        if not result.success:
            return

    await processing_msg.delete()

    if len(result.content) > TELEGRAM_TEXT_LIMIT:
        text_file = BufferedInputFile(
            file=result.content.encode("utf-8"),
            filename="transcription.txt",
        )
        await message.answer_document(
            text_file,
            caption=l10n.get("transcribe_result_file"),
        )
    else:
        await send_long_message(message, result.content)

    await state.clear()

    logger.info(
        "Транскрибация завершена для пользователя %d, длина=%d",
        message.from_user.id,
        len(result.content),
    )
