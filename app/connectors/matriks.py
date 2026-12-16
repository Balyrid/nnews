"""Matriks Haberler: sunucu tarafında üretilen HTML tablo."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..article import Article
from ..timeutil import IST, to_utc
from .base import Connector

_LOCATION_RE = re.compile(r"document\.location\s*=\s*'([^']+)'")


class MatriksHtmlConnector(Connector):
    type_name = "matriks_html"

    def fetch(self) -> list[Article]:
        resp = self.client.get(self.cfg.require("url"))
        return self.parse(resp.text)

    def parse(self, html: str) -> list[Article]:
        tree = HTMLParser(html)
        skip_kap = bool(self.cfg.opt("skip_kap", False))
        out = []
        for row in tree.css("table tbody tr"):
            m = _LOCATION_RE.search(row.attributes.get("onclick") or "")
            cells = [c.text(strip=True) for c in row.css("td")]
            if not m or len(cells) < 3:
                continue
            date_s, time_s, title = cells[0], cells[1], cells[2]
            if skip_kap and title.upper().startswith("KAP:"):
                continue
            try:
                published = to_utc(datetime.strptime(f"{date_s} {time_s}", "%d.%m.%Y %H:%M"), IST)
            except ValueError:
                published = None
            url = m.group(1)
            path = urlsplit(url).path.strip("/").split("/")
            categories = [path[-2]] if len(path) >= 2 else []
            if title.upper().startswith("KAP:"):
                categories.append("KAP")
            out.append(self.article(url=url, title=title, published_at=published, raw_categories=categories))
        return out
