"""Обработчик команды /generate — генерация описаний товаров для маркетплейсов.

Пользователь вводит название товара и его характеристики,
бот генерирует продающее описание для карточки на маркетплейсе.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, Message
from sqlalchemy.ext.asyncio import AsyncSession

from src.bot.states import GenerateStates
from src.db.base import DatabaseSession
from src.providers.ai.base import GenerationType
from src.services.ai_service import AIService, create_ai_service
from src.services.generation import ProductDescriptionService
from src.utils import send_chat_action, send_long_message
from src.utils.i18n import Localization
from src.utils.logging import get_logger

COMMAND = BotCommand(command="generate", description="📦 Описание товара")

router = Router(name="generate")
fsm_router = Router(name="generate_fsm")
logger = get_logger(__name__)


def _get_first_chat_model() -> str | None:
    """Найти первую доступную chat-модель в конфигурации."""
    ai_service = create_ai_service()
    for key, config in ai_service.get_available_models().items():
        if config.generation_type == "chat":
            return key
    return None


@router.message(Command(COMMAND))
async def cmd_generate(
    message: Message,
    state: FSMContext,
    l10n: Localization,
    ai_service: AIService | None = None,
) -> None:
    """Обработать команду /generate — начать генерацию описания товара."""
    if not message.from_user:
        return

    if ai_service is None:
        ai_service = create_ai_service()

    # Ищем первую доступную chat-модель
    model_key = _get_first_chat_model()
    if not model_key:
        await message.answer(l10n.get("no_models_available"))
        return

    await state.update_data(model_key=model_key)
    await state.set_state(GenerateStates.waiting_for_product_info)

    await message.answer(l10n.get("generate_enter_product_info"))

    logger.info("Пользователь %d начал /generate", message.from_user.id)


@fsm_router.message(
    GenerateStates.waiting_for_product_info, F.text, ~F.text.startswith("/")
)
async def handle_product_info(
    message: Message,
    state: FSMContext,
    l10n: Localization,
    ai_service: AIService | None = None,
    session_factory: Callable[
        [], AbstractAsyncContextManager[AsyncSession]
    ] = DatabaseSession,
) -> None:
    """Обработать описание товара и сгенерировать описание для карточки."""
    if not message.from_user or not message.text:
        return

    state_data = await state.get_data()
    model_key = state_data.get("model_key")

    if not model_key:
        await message.answer(l10n.get("generate_no_model"))
        return

    processing_msg = await message.answer(l10n.get("generate_processing"))

    async with session_factory() as session:
        generation_service = ProductDescriptionService(
            session, ai_service=ai_service
        )

        result = await generation_service.execute(
            telegram_user_id=message.from_user.id,
            model_key=model_key,
            processing_msg=processing_msg,
            l10n=l10n,
            product_info=message.text,
        )

        if not result.success:
            return

        await processing_msg.delete()

        await send_chat_action(message, GenerationType.CHAT)

        await send_long_message(message, result.content)

    await state.clear()

    logger.info(
        "Описание товара сгенерировано для пользователя %d",
        message.from_user.id,
    )
