"""JS ile yüklenen sayfalar için Playwright connector'ı (ör. Fintables). Opsiyonel, varsayılan kapalı.

Playwright yalnızca bu connector etkinse gerekir:
    pip install playwright && playwright install chromium
"""
from __future__ import annotations

from urllib.parse import urljoin

from ..article import Article
from ..http import FetchError
from ..timeutil import parse_datetime
from .base import Connector


class PlaywrightConnector(Connector):
    type_name = "playwright"

    def fetch(self) -> list[Article]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - opsiyonel bağımlılık
            raise FetchError("Playwright kurulu değil") from exc
        url = self.cfg.require("url")
        if not self.client.allowed(url):
            raise FetchError(f"robots.txt izin vermiyor: {url}")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page(user_agent=self.client.user_agent)
                page.goto(url, wait_until="networkidle", timeout=45_000)
                html = page.content()
            finally:
                browser.close()
        return self.parse(html, url)

    def parse(self, html: str, base_url: str) -> list[Article]:
        from selectolax.lexbor import LexborHTMLParser as HTMLParser

        tree = HTMLParser(html)
        out = []
        for item in tree.css(self.cfg.opt("item_selector", "article")):
            link_node = item.css_first(self.cfg.opt("link_selector", "a"))
            title_node = item.css_first(self.cfg.opt("title_selector", "a"))
            if not link_node or not title_node or not link_node.attributes.get("href"):
                continue
            time_node = item.css_first(self.cfg.opt("time_selector", "time"))
            published = None
            if time_node is not None:
                published = parse_datetime(time_node.attributes.get("datetime"), "Europe/Istanbul")
            out.append(
                self.article(
                    url=urljoin(base_url, link_node.attributes["href"]),
                    title=title_node.text(strip=True),
                    published_at=published,
                )
            )
        if not out:
            raise FetchError("sayfada haber bulunamadı (seçiciler güncel mi?)")
        return out
