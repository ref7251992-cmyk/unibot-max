"""API endpoint для webhook мессенджера MAX."""

from __future__ import annotations

from collections.abc import Callable
from json import JSONDecodeError
from typing import TYPE_CHECKING, Any, TypeVar

from fastapi import APIRouter, BackgroundTasks, Request, Response

from src.utils.logging import get_logger

if TYPE_CHECKING:
    from src.max.service import MaxBotService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/max", tags=["max"])

THandler = TypeVar("THandler", bound=Callable[..., Any])


def typed_post(*args: Any, **kwargs: Any) -> Callable[[THandler], THandler]:
    """Типизированный wrapper для router.post."""
    return router.post(*args, **kwargs)


async def _process_update(
    update_data: dict[str, Any], max_service: MaxBotService
) -> None:
    """Обработать входящий update MAX в фоновой задаче."""
    try:
        await max_service.handle_update(update_data)
    except Exception:
        logger.exception("Ошибка обработки MAX webhook update")


@typed_post("/webhook")
async def max_webhook(request: Request, background_tasks: BackgroundTasks) -> Response:
    """Принять webhook от MAX и быстро вернуть 200 OK."""
    try:
        update_data = await request.json()
    except JSONDecodeError:
        # MAX требует быстрый ответ 200, даже если payload повреждён.
        logger.warning("MAX webhook получен с невалидным JSON payload")
        return Response(status_code=200)

    logger.info(
        "MAX webhook получен: update_type=%s, chat_id=%s",
        update_data.get("update_type"),
        update_data.get("chat_id"),
    )

    max_service: MaxBotService | None = getattr(request.app.state, "max_service", None)
    if max_service is not None:
        background_tasks.add_task(_process_update, update_data, max_service)
    else:
        logger.warning(
            "MAX webhook получен, но интеграция не настроена "
            "(app.state.max_service=None)"
        )

    return Response(status_code=200)
