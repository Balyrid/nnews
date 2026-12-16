"""Ortak haber veri yapısı."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .normalize import article_id, canonicalize_url, clean_text, truncate
from .timeutil import utcnow


@dataclass
class Article:
    id: str
    source: str
    url: str
    title: str
    summary: str
    published_at: datetime | None
    fetched_at: datetime
    tickers: list[str] = field(default_factory=list)
    raw_categories: list[str] = field(default_factory=list)

    @classmethod
    def build(
        cls,
        *,
        source: str,
        url: str,
        title: str,
        summary: str | None = None,
        published_at: datetime | None = None,
        raw_categories: list[str] | None = None,
        tickers: list[str] | None = None,
        summary_max_chars: int = 300,
    ) -> "Article":
        canonical = canonicalize_url(url)
        summary_clean = clean_text(summary)
        title_clean = clean_text(title)
        if summary_clean == title_clean:
            summary_clean = ""
        return cls(
            id=article_id(canonical),
            source=source,
            url=canonical,
            title=title_clean,
            summary=truncate(summary_clean, summary_max_chars),
            published_at=published_at,
            fetched_at=utcnow(),
            tickers=list(tickers or []),
            raw_categories=[c for c in (clean_text(x) for x in (raw_categories or [])) if c],
        )
