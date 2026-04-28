"""Тесты MAX API клиента."""

from __future__ import annotations

import json

import httpx
import pytest

from src.max.client import MaxAPIClient
from src.max.service import MaxMenuButton


@pytest.mark.asyncio
async def test_send_text_with_inline_buttons_uses_max_payload_shape() -> None:
    """Проверить, что payload inline-кнопок соответствует формату MAX API."""
    captured_json: dict[str, object] = {}
    captured_params: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_json, captured_params
        captured_json = json.loads(request.content.decode("utf-8"))
        captured_params = dict(request.url.params)
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    http_client = httpx.AsyncClient(
        base_url="https://platform-api.max.ru",
        timeout=5.0,
        headers={"Authorization": "token"},
        transport=transport,
    )
    client = MaxAPIClient(
        token="token",
        api_base_url="https://platform-api.max.ru",
        send_message_path="/messages",
        timeout_seconds=5.0,
        http_client=http_client,
    )

    await client.send_text(
        chat_id=123,
        text="hello",
        inline_buttons=[[MaxMenuButton(text="Выбрать модель", payload="/models")]],
    )

    assert captured_params["chat_id"] == "123"
    assert captured_json["text"] == "hello"
    assert captured_json["notify"] is True
    attachments = captured_json["attachments"]
    assert isinstance(attachments, list)
    assert attachments[0]["type"] == "inline_keyboard"
    buttons = attachments[0]["payload"]["buttons"]
    assert buttons[0][0]["type"] == "message"
    assert buttons[0][0]["text"] == "Выбрать модель"
    assert buttons[0][0]["payload"] == "/models"

    await client.close()
