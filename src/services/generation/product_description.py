"""Сервис генерации описаний товаров для маркетплейсов.

Использует chat-модель с промптом, оптимизированным под
продающие описания для карточек товаров (Wildberries, Ozon, Amazon и др.).
"""

from typing import Any

from typing_extensions import override

from src.core.exceptions import GenerationError
from src.services.generation.base import BaseGenerationService, GenerationResult
from src.utils.logging import get_logger

logger = get_logger(__name__)

# Промпт, собранный из лучших практик копирайтинга для маркетплейсов:
# - SEO-ключевые слова вплетены естественно
# - Структура: выгоды → описание → характеристики
# - Эмоциональные триггеры для повышения конверсии
# - Формат адаптирован под карточки Wildberries/Ozon
PRODUCT_DESCRIPTION_SYSTEM_PROMPT = (
    "Ты — профессиональный копирайтер для маркетплейсов "
    "(Wildberries, Ozon, Amazon). "
    "Создавай продающие описания товаров.\n\n"
    "СТРУКТУРА ОПИСАНИЯ:\n"
    "1. Заголовок — ёмкий, с главным преимуществом товара\n"
    "2. Ключевые выгоды — 4-6 пунктов с эмодзи, "
    "каждый начинается с выгоды для покупателя\n"
    "3. Подробное описание — 2-3 абзаца, "
    "раскрывающих ценность товара\n"
    "4. Характеристики — список технических параметров\n\n"
    "ПРАВИЛА КОПИРАЙТИНГА:\n"
    "- Пиши выгоды, а не характеристики "
    '("Не промокнете под дождём" '
    'вместо "Водонепроницаемый")\n'
    "- Обращайся к покупателю на «вы»\n"
    "- Используй конкретные цифры и факты\n"
    "- Вплетай ключевые слова для поиска "
    "на маркетплейсе естественно\n"
    "- Добавляй эмоциональные триггеры: "
    "комфорт, безопасность, экономия, статус\n"
    "- Пиши кратко и по делу — без воды "
    "и канцеляризмов\n"
    "- Длина: 1000-2000 символов\n\n"
    "ФОРМАТ: простой текст с эмодзи, "
    "без HTML-тегов и markdown-разметки."
)


class ProductDescriptionService(BaseGenerationService):
    """Сервис генерации описаний товаров для карточек маркетплейсов.

    Принимает название и характеристики товара, генерирует
    продающее описание через chat-модель с промптом-экспертом.
    """

    generation_type = "product_description"

    @override
    async def _perform_generation(
        self, model_key: str, **generation_params: Any
    ) -> GenerationResult:
        """Сгенерировать описание товара.

        Args:
            model_key: Ключ chat-модели из config.yaml.
            **generation_params:
                - product_info: str — название и характеристики товара от пользователя.
        """
        product_info: str = generation_params.get("product_info", "")

        if not product_info:
            raise ValueError("product_info is required")

        messages = [
            {"role": "system", "content": PRODUCT_DESCRIPTION_SYSTEM_PROMPT},
            {"role": "user", "content": product_info},
        ]

        result = await self.ai_service.generate(
            model_key=model_key,
            prompt="",
            messages=messages,
        )

        if not result.content or not isinstance(result.content, str):
            raise GenerationError(
                "AI returned empty response",
                provider="ai_service",
                model_id=model_key,
            )

        logger.info(
            "Описание товара сгенерировано: model=%s, длина=%d",
            model_key,
            len(result.content),
        )

        return GenerationResult(
            content=result.content,
            success=True,
            usage=result.usage,
        )
