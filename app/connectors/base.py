"""Connector ortak arayüzü."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ..article import Article
from ..http import PoliteClient


@dataclass
class SourceConfig:
    id: str
    name: str
    type: str
    enabled: bool = True
    homepage: str = ""
    interval_minutes: int = 15
    summary_max_chars: int = 300
    options: dict[str, Any] = field(default_factory=dict)
    popular: list[dict[str, Any]] = field(default_factory=list)

    def opt(self, key: str, default: Any = None) -> Any:
        return self.options.get(key, default)

    def require(self, key: str) -> Any:
        if key not in self.options:
            raise ValueError(f"[{self.id}] '{key}' alanı sources.yaml içinde zorunlu")
        return self.options[key]


class Connector(ABC):
    type_name: ClassVar[str]

    def __init__(self, cfg: SourceConfig, client: PoliteClient) -> None:
        self.cfg = cfg
        self.client = client

    @abstractmethod
    def fetch(self) -> list[Article]:
        """Kaynaktaki son haberleri döndürür."""

    def article(self, **kwargs: Any) -> Article:
        return Article.build(source=self.cfg.id, summary_max_chars=self.cfg.summary_max_chars, **kwargs)
