"""RSS/Atom beslemeleri için genel connector."""
from __future__ import annotations

import calendar
import logging
from datetime import datetime, timezone

import feedparser

from ..article import Article
from ..http import FetchError
from ..timeutil import parse_datetime
from .base import Connector

log = logging.getLogger(__name__)


class RssConnector(Connector):
    type_name = "rss"

    def fetch(self) -> list[Article]:
        feeds: list[str] = self.cfg.opt("feeds") or [self.cfg.require("url")]
        articles: list[Article] = []
        errors: list[str] = []
        for feed_url in feeds:
            try:
                resp = self.client.get(feed_url)
            except FetchError as exc:
                log.warning("[%s] besleme alınamadı: %s", self.cfg.id, exc)
                errors.append(str(exc))
                continue
            articles.extend(self.parse(resp.content))
        if errors and not articles:
            raise FetchError("; ".join(errors))
        return articles

    def parse(self, content: bytes | str) -> list[Article]:
        parsed = feedparser.parse(content)
        if parsed.bozo and not parsed.entries:
            raise FetchError(f"besleme çözülemedi: {parsed.bozo_exception}")
        naive_tz = self.cfg.opt("naive_timezone", "UTC")
        out = []
        for entry in parsed.entries:
            link = entry.get("link")
            title = entry.get("title")
            if not link or not title:
                continue
            out.append(
                self.article(
                    url=link,
                    title=title,
                    summary=entry.get("summary"),
                    published_at=self._entry_date(entry, naive_tz),
                    raw_categories=[t.get("term", "") for t in entry.get("tags", [])],
                )
            )
        return out

    @staticmethod
    def _entry_date(entry: dict, naive_tz: str) -> datetime | None:
        for key in ("published", "updated", "created"):
            dt = parse_datetime(entry.get(key), naive_tz)
            if dt:
                return dt
        for key in ("published_parsed", "updated_parsed"):
            st = entry.get(key)
            if st:
                return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
        return None
