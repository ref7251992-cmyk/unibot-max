"""Тесты для API endpoint MAX webhook."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.max import router


@pytest.fixture
def test_app() -> FastAPI:
    """Создать тестовое FastAPI приложение с MAX router."""
    app = FastAPI()
    app.include_router(router)
    app.state.max_service = MagicMock()
    return app


@pytest.fixture
def client(test_app: FastAPI) -> TestClient:
    """Создать тестовый HTTP-клиент."""
    return TestClient(test_app)


class TestMaxWebhook:
    """Тесты endpoint POST /api/max/webhook."""

    def test_max_webhook_returns_200_ok(self, client: TestClient) -> None:
        """Проверить, что endpoint всегда возвращает 200 OK."""
        update_data = {
            "update_type": "bot_started",
            "chat_id": 123456789,
            "payload": "promo_test",
        }
        response = client.post("/api/max/webhook", json=update_data)
        assert response.status_code == 200

    @patch("src.api.max._process_update", new_callable=AsyncMock)
    def test_max_webhook_schedules_background_task(
        self, mock_process_update: AsyncMock, client: TestClient
    ) -> None:
        """Проверить, что обработка ставится в background task."""
        update_data = {
            "update_type": "message_created",
            "chat_id": 123456789,
            "text": "Привет",
        }
        response = client.post("/api/max/webhook", json=update_data)
        assert response.status_code == 200
        mock_process_update.assert_called_once()

    @patch("src.api.max._process_update", new_callable=AsyncMock)
    def test_max_webhook_passes_correct_args(
        self,
        mock_process_update: AsyncMock,
        client: TestClient,
        test_app: FastAPI,
    ) -> None:
        """Проверить передачу аргументов в фоновую задачу."""
        update_data = {
            "update_type": "message_created",
            "chat_id": 42,
            "text": "тест",
        }
        client.post("/api/max/webhook", json=update_data)

        mock_process_update.assert_called_once()
        call_args = mock_process_update.call_args
        assert call_args.args[0] == update_data
        assert call_args.args[1] == test_app.state.max_service

    def test_max_webhook_returns_200_without_service(self, client: TestClient) -> None:
        """Проверить, что при отсутствии max_service ответ всё равно 200."""
        client.app_state["max_service"] = None
        update_data: dict[str, Any] = {}
        response = client.post("/api/max/webhook", json=update_data)
        assert response.status_code == 200

    def test_max_webhook_returns_200_for_invalid_json(self, client: TestClient) -> None:
        """Проверить, что невалидный JSON не вызывает 500."""
        response = client.post(
            "/api/max/webhook",
            content="{invalid-json}",
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_process_update_handles_service_error_gracefully(self) -> None:
        """Проверить, что ошибка сервиса не пробрасывается наружу."""
        from src.api.max import _process_update

        max_service = MagicMock()
        max_service.handle_update = AsyncMock(side_effect=RuntimeError("test"))
        await _process_update({"update_type": "message_created"}, max_service)
        max_service.handle_update.assert_called_once()
