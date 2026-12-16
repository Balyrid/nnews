"""WordPress REST API (ör. Midas 'Midas'ın Kulakları' akışı)."""
from __future__ import annotations

from ..article import Article
from ..timeutil import parse_datetime
from .base import Connector

FIELDS = "id,date_gmt,link,title,excerpt"


class WordPressJsonConnector(Connector):
    type_name = "wp_json"

    def fetch(self) -> list[Article]:
        params = {"per_page": int(self.cfg.opt("per_page", 30)), "_fields": FIELDS}
        resp = self.client.get(self.cfg.require("url"), params=params)
        return self.parse(resp.json())

    def parse(self, posts: list[dict]) -> list[Article]:
        out = []
        for post in posts:
            link = post.get("link")
            title = (post.get("title") or {}).get("rendered")
            if not link or not title:
                continue
            out.append(
                self.article(
                    url=link,
                    title=title,
                    summary=(post.get("excerpt") or {}).get("rendered"),
                    # date_gmt WordPress'te saat dilimsiz UTC'dir
                    published_at=parse_datetime(post.get("date_gmt"), "UTC"),
                )
            )
        return out
