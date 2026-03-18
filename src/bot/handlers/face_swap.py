"""Обработчик команды /face_swap — замена лица на изображении.

Двухшаговый процесс:
1. Пользователь отправляет целевое фото (на нём будет заменено лицо)
2. Пользователь отправляет фото с лицом-источником

Результат: изображение с заменённым лицом.
Использует GPT-5 Image через RouterAI (мультимодальный Chat Completions).
"""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, Message

from src.bot.states import FaceSwapStates
from src.bot.utils.billing import (
    charge_after_delivery,
    check_billing_and_show_error,
)
from src.core.exceptions import GenerationError
from src.db.base import DatabaseSession
from src.db.exceptions import DatabaseError, UserNotFoundError
from src.db.repositories import UserRepository
from src.services.ai_service import AIService, create_ai_service
from src.services.billing_service import create_billing_service
from src.utils import create_input_file_from_url
from src.utils.i18n import Localization
from src.utils.logging import get_logger

COMMAND = BotCommand(command="face_swap", description="🎭 Замена лица")

router = Router(name="face_swap")
fsm_router = Router(name="face_swap_fsm")
logger = get_logger(__name__)

GENERATION_TYPE_FACE_SWAP = "face_swap"
FACE_SWAP_MODEL_KEY = "face-swap"


async def _download_image(bot: Bot, file_id: str) -> bytes | None:
    """Скачать изображение из Telegram по file_id."""
    file = await bot.get_file(file_id)
    if not file.file_path:
        return None

    image_bytes = await bot.download_file(file.file_path)
    if not image_bytes:
        return None

    return image_bytes.read()


async def _handle_error(
    error: Exception,
    processing_msg: Message,
    l10n: Localization,
    user_id: int,
) -> None:
    """Обработать ошибки при замене лица."""
    if isinstance(error, UserNotFoundError):
        await processing_msg.edit_text(l10n.get("error_user_not_found"))
        logger.warning("Незарегистрированный пользователь: %d", user_id)
    elif isinstance(error, GenerationError):
        await processing_msg.edit_text(l10n.get("face_swap_generation_error"))
        logger.error("Ошибка AI face swap: error=%s", error.message)
    elif isinstance(error, DatabaseError):
        key = "error_db_temporary" if error.retryable else "error_db_permanent"
        await processing_msg.edit_text(l10n.get(key))
        logger.error("Ошибка БД: error=%s", error.message)
    else:
        await processing_msg.edit_text(l10n.get("generation_unexpected_error"))
        logger.exception("Неожиданная ошибка face swap: user_id=%d", user_id)


async def _run_face_swap(
    bot: Bot,
    user_id: int,
    file_ids: tuple[str, str],
    ai_service: AIService,
    processing_msg: Message,
    l10n: Localization,
) -> str | None:
    """Проверить биллинг, скачать фото, вызвать AI. Вернуть URL результата."""
    target_file_id, source_file_id = file_ids

    async with DatabaseSession() as session:
        user_repo = UserRepository(session)
        user = await user_repo.get_by_telegram_id(user_id)
        if not user:
            raise UserNotFoundError(user_id)

        billing = create_billing_service(session)
        cost = await check_billing_and_show_error(
            billing, user, FACE_SWAP_MODEL_KEY, processing_msg, l10n
        )
        if cost is None:
            return None

        target_data = await _download_image(bot, target_file_id)
        source_data = await _download_image(bot, source_file_id)

        if not target_data or not source_data:
            await processing_msg.edit_text(l10n.get("face_swap_download_error"))
            return None

        result = await ai_service.generate(
            model_key=FACE_SWAP_MODEL_KEY,
            prompt="",
            target_image=target_data,
            source_face=source_data,
        )

        if not result.content or not isinstance(result.content, str):
            await processing_msg.edit_text(l10n.get("face_swap_empty_response"))
            return None

        await charge_after_delivery(
            billing,
            user,
            FACE_SWAP_MODEL_KEY,
            cost,
            GENERATION_TYPE_FACE_SWAP,
        )

    return result.content


@router.message(Command(COMMAND))
async def cmd_face_swap(
    message: Message,
    state: FSMContext,
    l10n: Localization,
) -> None:
    """Обработать команду /face_swap — начать процесс замены лица."""
    if not message.from_user:
        return

    await state.set_state(FaceSwapStates.waiting_for_target_image)
    await message.answer(l10n.get("face_swap_send_target"))
    logger.info("Пользователь %d начал /face_swap", message.from_user.id)


@fsm_router.message(FaceSwapStates.waiting_for_target_image, F.photo)
async def handle_target_image(
    message: Message,
    state: FSMContext,
    l10n: Localization,
) -> None:
    """Обработать целевое изображение (шаг 1/2)."""
    if not message.from_user or not message.photo:
        return

    photo = message.photo[-1]
    await state.update_data(target_file_id=photo.file_id)
    await state.set_state(FaceSwapStates.waiting_for_source_face)
    await message.answer(l10n.get("face_swap_send_source"))

    logger.info(
        "Пользователь %d загрузил целевое фото: file_id=%s",
        message.from_user.id,
        photo.file_id,
    )


@fsm_router.message(
    FaceSwapStates.waiting_for_target_image,
    ~F.photo,
    ~F.text.startswith("/"),
)
async def handle_invalid_target(message: Message, l10n: Localization) -> None:
    """Сообщение без фото на шаге 1."""
    await message.answer(l10n.get("face_swap_please_send_photo"))


@fsm_router.message(
    FaceSwapStates.waiting_for_source_face,
    ~F.photo,
    ~F.text.startswith("/"),
)
async def handle_invalid_source(message: Message, l10n: Localization) -> None:
    """Сообщение без фото на шаге 2."""
    await message.answer(l10n.get("face_swap_please_send_photo"))


@fsm_router.message(FaceSwapStates.waiting_for_source_face, F.photo)
async def handle_source_face(
    message: Message,
    state: FSMContext,
    bot: Bot,
    l10n: Localization,
    ai_service: AIService | None = None,
) -> None:
    """Обработать фото с лицом-источником (шаг 2/2) и выполнить замену."""
    if not message.from_user or not message.photo:
        return

    state_data = await state.get_data()
    target_file_id = state_data.get("target_file_id")

    if not target_file_id:
        await message.answer(l10n.get("face_swap_target_not_found"))
        await state.clear()
        return

    if ai_service is None:
        ai_service = create_ai_service()

    source_photo = message.photo[-1]
    processing_msg = await message.answer(l10n.get("face_swap_processing"))

    try:
        image_url = await _run_face_swap(
            bot=bot,
            user_id=message.from_user.id,
            file_ids=(target_file_id, source_photo.file_id),
            ai_service=ai_service,
            processing_msg=processing_msg,
            l10n=l10n,
        )
    except (UserNotFoundError, GenerationError, DatabaseError) as e:
        await _handle_error(e, processing_msg, l10n, message.from_user.id)
        return

    if not image_url:
        return

    await processing_msg.delete()

    try:
        await message.answer_photo(
            photo=create_input_file_from_url(image_url),
            caption=l10n.get("face_swap_completed"),
            request_timeout=120,
        )
    except Exception:
        logger.exception(
            "Ошибка отправки face swap | user_id=%d",
            message.from_user.id,
        )
        await message.answer(l10n.get("imagine_send_error"))
        return

    await state.clear()
    logger.info("Face swap выполнен: user_id=%d", message.from_user.id)
