"""Интеграция с мессенджером MAX."""

from src.max.adapter import parse_max_update
from src.max.client import MaxAPIClient
from src.max.service import MaxBotService

__all__ = ["MaxAPIClient", "MaxBotService", "parse_max_update"]
