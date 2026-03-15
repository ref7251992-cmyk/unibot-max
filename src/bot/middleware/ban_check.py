"""Middleware для проверки бана пользователя.

Проверяет флаг is_blocked в БД. Заблокированным пользователям
отправляется сообщение и дальнейшая обработка прекращается.

Порядок в цепочке middleware:
    PrivateChatMiddleware → LanguageMiddleware → BanCheckMiddleware → ...

BanCheckMiddleware ставится ПОСЛЕ LanguageMiddleware, чтобы иметь
доступ к объекту Localization для локализованного сообщения о бане.
"""

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Protocol

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from typing_extensions import override

from src.utils.logging import get_logger

if TYPE_CHECKING:
    from contextlib import AbstractAsyncContextManager

    from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)


class SessionFactory(Protocol):
    """Протокол фабрики сессий БД (для DI в тестах)."""

    def __call__(self) -> "AbstractAsyncContextManager[AsyncSession]":
        """Создать контекстный менеджер сессии."""
        ...


class BanCheckMiddleware(BaseMiddleware):
    """Middleware для блокировки забаненных пользователей.

    Проверяет поле is_blocked у пользователя в БД.
    Если True — отправляет сообщение о бане и прекращает обработку.
    """

    def __init__(self, session_factory: SessionFactory) -> None:
        super().__init__()
        self._session_factory = session_factory

    @override
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        telegram_user = data.get("event_from_user")
        if telegram_user is None:
            return await handler(event, data)

        is_blocked = await self._check_is_blocked(telegram_user.id)
        if not is_blocked:
            return await handler(event, data)

        logger.info(
            "Заблокированный пользователь %d попытался взаимодействовать с ботом",
            telegram_user.id,
        )

        # Отправляем сообщение о бане
        from src.utils.i18n import Localization

        l10n: Localization | None = data.get("l10n")
        ban_text = l10n.get("user_banned") if l10n else "Вы заблокированы."

        if isinstance(event, Message):
            await event.answer(ban_text)
        elif isinstance(event, CallbackQuery):
            await event.answer(ban_text, show_alert=True)

        return None

    async def _check_is_blocked(self, telegram_id: int) -> bool:
        """Проверить, заблокирован ли пользователь."""
        from src.db.models.user import User
        from sqlalchemy import select

        try:
            async with self._session_factory() as session:
                stmt = select(User.is_blocked).where(
                    User.telegram_id == telegram_id
                )
                result = await session.execute(stmt)
                is_blocked = result.scalar_one_or_none()
                return bool(is_blocked)
        except Exception:
            # При ошибке БД — пропускаем, чтобы не блокировать пользователя
            logger.exception(
                "Ошибка проверки бана для telegram_id=%d", telegram_id
            )
            return False


def create_ban_check_middleware() -> BanCheckMiddleware:
    """Создать middleware с реальной фабрикой сессий."""
    from src.db.base import DatabaseSession

    return BanCheckMiddleware(session_factory=DatabaseSession)
