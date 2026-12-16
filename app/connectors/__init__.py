"""Connector kaydı: sources.yaml'daki `type` → sınıf."""
from __future__ import annotations

from .base import Connector, SourceConfig
from .matriks import MatriksHtmlConnector
from .playwright_page import PlaywrightConnector
from .rss import RssConnector
from .wp_json import WordPressJsonConnector
from .x_api import XApiConnector

REGISTRY: dict[str, type[Connector]] = {
    cls.type_name: cls
    for cls in (RssConnector, MatriksHtmlConnector, WordPressJsonConnector, XApiConnector, PlaywrightConnector)
}

__all__ = ["REGISTRY", "Connector", "SourceConfig"]
