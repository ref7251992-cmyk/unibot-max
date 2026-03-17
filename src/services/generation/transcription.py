"""Сервис транскрибации аудио/видео в текст.

Принимает аудиоданные (bytes) и передаёт в STT-модель (Whisper)
через ai_service.generate. Возвращает распознанный текст.
"""

from typing import Any

from typing_extensions import override

from src.core.exceptions import GenerationError
from src.services.generation.base import BaseGenerationService, GenerationResult
from src.utils.logging import get_logger

logger = get_logger(__name__)


class TranscriptionService(BaseGenerationService):
    """Сервис распознавания речи из аудио/видеофайлов.

    Принимает байты аудиофайла, отправляет в STT-провайдер
    и возвращает распознанный текст.
    """

    generation_type = "stt"

    @override
    async def _perform_generation(
        self, model_key: str, **generation_params: Any
    ) -> GenerationResult:
        """Распознать речь из аудиоданных.

        Args:
            model_key: Ключ STT-модели из config.yaml.
            **generation_params:
                - audio_data: bytes — аудиоданные для распознавания.
                - audio_format: str — формат аудио (ogg, mp3, wav и т.д.).
        """
        audio_data: bytes | None = generation_params.get("audio_data")
        audio_format: str = generation_params.get("audio_format", "ogg")

        if not audio_data:
            raise ValueError("audio_data is required")

        result = await self.ai_service.generate(
            model_key=model_key,
            prompt="",
            audio_data=audio_data,
            audio_format=audio_format,
        )

        if not result.content or not isinstance(result.content, str):
            raise GenerationError(
                "STT вернул пустой результат",
                provider="ai_service",
                model_id=model_key,
            )

        logger.info(
            "Транскрибация завершена: model=%s, длина текста=%d",
            model_key,
            len(result.content),
        )

        return GenerationResult(
            content=result.content,
            success=True,
            usage=result.usage,
        )
