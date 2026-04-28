"""HTTP-клиент для отправки сообщений в MAX API."""

from __future__ import annotations

import httpx

from src.max.service import MaxMenuButton
from src.utils.logging import get_logger

logger = get_logger(__name__)


class MaxAPIClient:
    """Клиент исходящих запросов к MAX API."""

    def __init__(
        self,
        token: str,
        api_base_url: str,
        send_message_path: str,
        timeout_seconds: float,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._send_message_path = self._normalize_path(send_message_path)
        if http_client is not None:
            self._client = http_client
        else:
            self._client = httpx.AsyncClient(
                base_url=api_base_url.rstrip("/"),
                timeout=timeout_seconds,
                headers={"Authorization": token},
            )

    @staticmethod
    def _normalize_path(path: str) -> str:
        """Нормализовать путь endpoint, чтобы избежать двойных слешей."""
        if path.startswith("/"):
            return path
        return f"/{path}"

    async def send_text(
        self,
        chat_id: int,
        text: str,
        inline_buttons: list[list[MaxMenuButton]] | None = None,
    ) -> None:
        """Отправить текстовое сообщение в чат MAX."""
        body: dict[str, object] = {"text": text, "notify": True}
        if inline_buttons:
            buttons_payload: list[list[dict[str, str]]] = []
            for row in inline_buttons:
                payload_row: list[dict[str, str]] = []
                for button in row:
                    payload_row.append(
                        {
                            "type": button.button_type,
                            "text": button.text,
                            "payload": button.payload,
                        }
                    )
                buttons_payload.append(payload_row)

            # MAX принимает inline-клавиатуру через attachments.
            body["attachments"] = [
                {
                    "type": "inline_keyboard",
                    "payload": {
                        "buttons": buttons_payload
                    },
                }
            ]

        try:
            response = await self._client.post(
                self._send_message_path,
                params={"chat_id": chat_id},
                json=body,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            # Логируем тело ответа MAX API, чтобы быстро понять причину 4xx/5xx.
            error_body = error.response.text
            logger.error(
                "Ошибка отправки в MAX API: status=%s, url=%s, body=%s",
                error.response.status_code,
                error.request.url,
                error_body[:1000],
            )
            raise

    async def close(self) -> None:
        """Закрыть HTTP-сессию."""
        await self._client.aclose()
