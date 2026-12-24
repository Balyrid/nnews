"""Dış sinyal verilerini ağdan çekip önbelleğe (veritabanına) yazar.

Her parça bağımsızdır: biri hata verirse (ör. Wikimedia 429) diğerleri yine güncellenir.
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import feedparser
import yaml
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ..connectors import SourceConfig
from ..db import EventRow, PopularItem, TrendInterest, TrendingSearch, WikiTopView
from ..http import FetchError, PoliteClient
from ..normalize import article_id, canonicalize_url, clean_text, is_web_url
from ..settings import get_settings
from ..textfeat import fold
from ..timeutil import utcnow
from .trends_backends import TrendsBackend, make_backend

log = logging.getLogger(__name__)

HT_NS = "{https://trends.google.com/trending/rss}"
WIKI_TOP = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{project}/all-access/{y}/{m:02d}/{d:02d}"


def load_signals_config(path: Path | None = None) -> dict:
    path = path or get_settings().config_dir / "signals.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def parse_traffic(text: str | None) -> int:
    """'100+' → 100, '2K+' → 2000, '1M+' → 1_000_000, '10.000+' → 10000."""
    if not text:
        return 0
    t = text.strip().upper().replace("+", "").replace(",", "").replace(" ", "")
    mult = 1
    if t.endswith(("K", "B")):  # B: Türkçe "bin"
        mult, t = 1000, t[:-1]
    elif t.endswith("M"):
        mult, t = 1_000_000, t[:-1]
    t = t.replace(".", "") if re.fullmatch(r"\d{1,3}(\.\d{3})+", t) else t
    try:
        return int(float(t) * mult)
    except ValueError:
        return 0


def parse_trending_rss(content: bytes) -> list[dict]:
    root = ET.fromstring(content)
    out = []
    for item in root.iter("item"):
        kw = (item.findtext("title") or "").strip()
        if not kw:
            continue
        news = [clean_text(n.findtext(f"{HT_NS}news_item_title")) for n in item.iter(f"{HT_NS}news_item")]
        out.append({
            "keyword": kw,
            "traffic": parse_traffic(item.findtext(f"{HT_NS}approx_traffic")),
            "news_titles": [n for n in news if n],
        })
    return out


def interest_ratio(vals: list[float], recent_n: int) -> tuple[float, float, float | None]:
    """Son `recent_n` saatin ilgisi, önceki günlerin aynı saatlerinin ortalaması ve oranları.
    Günün saatine göre doğal iniş çıkış böylece sıçrama sayılmaz. Bir günden kısa seride kalanın ortalaması alınır.
    Payda en az 1'dir: neredeyse hiç aranmayan bir kodda tek arama sıçrama görünmesin."""
    recent, older = vals[-recent_n:], vals[:-recent_n]
    if not recent or not older:
        return (sum(recent) / len(recent) if recent else 0.0), 0.0, None
    n = len(vals)
    same = [vals[i - 24 * d] for i in range(n - len(recent), n) for d in range(1, i // 24 + 1)]
    base = same or older
    r, b = sum(recent) / len(recent), sum(base) / len(base)
    return r, b, r / max(b, 1.0)


def parse_popular_html(html: str, base_url: str, selector: str) -> list[tuple[str, str]]:
    tree = LexborHTMLParser(html)
    seen: dict[str, str] = {}
    for a in tree.css(selector):
        href = a.attributes.get("href")
        if not href:
            continue
        url = canonicalize_url(urljoin(base_url, href))
        if not is_web_url(url):
            continue
        title = clean_text(a.attributes.get("title") or a.text(strip=True))
        if url not in seen:
            seen[url] = title
    return list(seen.items())


def parse_popular_rss(content: bytes) -> list[tuple[str, str]]:
    parsed = feedparser.parse(content)
    out: dict[str, str] = {}
    for e in parsed.entries:
        if e.get("link") and is_web_url(canonicalize_url(e["link"])):
            out.setdefault(canonicalize_url(e["link"]), clean_text(e.get("title")))
    return list(out.items())


def parse_wiki_top(payload: dict) -> list[tuple[str, int, int]]:
    items = payload.get("items") or []
    if not items:
        return []
    return [(a["article"], int(a["views"]), int(a["rank"])) for a in items[0].get("articles", [])]


@dataclass
class RefreshStats:
    trending: int = 0
    interest: int = 0
    popular: int = 0
    wiki_days: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class SignalRefresher:
    def __init__(self, Session: sessionmaker[Session], client: PoliteClient, sources: list[SourceConfig],
                 cfg: dict | None = None, backend: TrendsBackend | None = None) -> None:
        self.Session = Session
        self.client = client
        self.sources = sources
        self.cfg = cfg if cfg is not None else load_signals_config()
        g = self.cfg.get("google_trends", {}) or {}
        self.backend = backend if backend is not None else make_backend(
            g.get("backend", "trendspy"), float(g.get("request_delay_seconds", 5)))

    def run(self, only: str | None = None, now: datetime | None = None) -> RefreshStats:
        now = now or utcnow()
        st = RefreshStats()
        steps = {
            "trends": self.refresh_trending,
            "interest": self.refresh_interest,
            "popular": self.refresh_popular,
            "wiki": self.refresh_wiki,
        }
        for name, fn in steps.items():
            if only and only != name and not (only == "trends" and name == "interest"):
                continue
            try:
                fn(now, st)
            except Exception as exc:  # noqa: BLE001 - bir sinyalin hatası diğerlerini durdurmamalı
                log.warning("Sinyal yenileme hatası (%s): %s", name, exc)
                st.errors.append(f"{name}: {type(exc).__name__}: {exc}")
        return st

    # --------------------------------------------------------------- Trends
    def refresh_trending(self, now: datetime, st: RefreshStats) -> None:
        g = self.cfg.get("google_trends", {}) or {}
        if not g.get("enabled", True) or not g.get("trending_rss"):
            return
        items = parse_trending_rss(self.client.get(g["trending_rss"]).content)
        day = now.strftime("%Y-%m-%d")
        with self.Session.begin() as s:
            for it in items:
                key = f"{day}:{fold(it['keyword'])}"[:200]
                row = s.get(TrendingSearch, key)
                if row is None:
                    row = TrendingSearch(id=key, keyword=it["keyword"], first_seen=now)
                    s.add(row)
                row.traffic = max(row.traffic or 0, it["traffic"])
                row.news_titles = it["news_titles"] or row.news_titles or []
                row.last_seen = now
            s.execute(delete(TrendingSearch).where(TrendingSearch.last_seen < now - timedelta(days=14)))
        st.trending = len(items)

    def _interest_keywords(self, s: Session, now: datetime) -> list[str]:
        g = self.cfg.get("google_trends", {}) or {}
        kws = list(g.get("keywords") or [])
        since = (now - timedelta(hours=24)).replace(tzinfo=None)
        counts: Counter[str] = Counter()
        for tickers in s.scalars(select(EventRow.tickers).where(EventRow.last_seen >= since)):
            counts.update(tickers or [])
        # Belirsiz kodlar (HEDEF, GLYHO...) Google'da sıradan kelime olarak aranır; ilgi verisi yanıltıcı olur
        from ..tickers import TickerExtractor

        comp = TickerExtractor.from_csv(get_settings().config_dir / "bist_companies.csv").companies
        ok = [t for t, _ in counts.most_common() if t in comp and not comp[t].ambiguous]
        kws += ok[: int(g.get("max_tickers", 10))]
        return list(dict.fromkeys(kws))

    def refresh_interest(self, now: datetime, st: RefreshStats) -> None:
        g = self.cfg.get("google_trends", {}) or {}
        if not g.get("enabled", True) or self.backend is None:
            return
        every = timedelta(minutes=float(g.get("interest_refresh_minutes", 120)))
        with self.Session() as s:
            kws = self._interest_keywords(s, now)
            fresh = {r.keyword for r in s.scalars(select(TrendInterest)) if r.fetched_at >= now - every}
        with self.Session.begin() as s:  # artık izlenmeyen kelimeler (dünün hisseleri vb.) puanlamaya girmesin
            s.execute(delete(TrendInterest).where(TrendInterest.keyword.not_in(kws)))
        todo = [k for k in kws if k not in fresh]
        recent_n = int(g.get("recent_hours", 6))
        for i in range(0, len(todo), 5):
            batch = todo[i:i + 5]
            series = self.backend.interest(batch, g.get("geo", "TR"), g.get("timeframe", "now 7-d"))
            with self.Session.begin() as s:
                for kw in batch:
                    vals = series.get(kw) or []
                    r_mean, b_mean, ratio = interest_ratio(vals, recent_n)
                    row = s.get(TrendInterest, kw) or TrendInterest(keyword=kw)
                    row.fetched_at, row.recent, row.baseline = now, r_mean, b_mean
                    row.ratio = ratio
                    s.merge(row)
            st.interest += len(batch)

    # -------------------------------------------------------------- Popüler
    def refresh_popular(self, now: datetime, st: RefreshStats) -> None:
        if not (self.cfg.get("en_cok_okunan", {}) or {}).get("enabled", True):
            return
        for src in self.sources:
            for lst in src.popular:
                try:
                    resp = self.client.get(lst["url"])
                    if lst.get("type") == "html":
                        items = parse_popular_html(resp.text, lst["url"], lst["selector"])
                    else:
                        items = parse_popular_rss(resp.content)
                except (FetchError, KeyError) as exc:
                    st.errors.append(f"popular[{src.id}]: {exc}")
                    continue
                with self.Session.begin() as s:
                    for rank, (url, title) in enumerate(items, start=1):
                        pid = article_id(f"{src.id}|{url}")
                        row = s.get(PopularItem, pid)
                        if row is None:
                            row = PopularItem(id=pid, source=src.id, url=url, title=title, best_rank=rank,
                                              list_size=len(items), first_seen=now)
                            s.add(row)
                        row.best_rank = min(row.best_rank, rank)
                        row.list_size = len(items)
                        row.last_seen = now
                st.popular += len(items)
        with self.Session.begin() as s:
            s.execute(delete(PopularItem).where(PopularItem.last_seen < now - timedelta(days=7)))

    # ------------------------------------------------------------- Vikipedi
    def refresh_wiki(self, now: datetime, st: RefreshStats) -> None:
        w = self.cfg.get("wikipedia", {}) or {}
        if not w.get("enabled", True):
            return
        project = w.get("project", "tr.wikipedia")
        history = int(w.get("history_days", 7))
        with self.Session() as s:
            have = set(s.scalars(select(WikiTopView.day).distinct()))
        # Dünün verisi genelde gece yayımlanır; en yeni günden geriye, eksik günleri doldur (tur başına en fazla 3)
        fetched = 0
        for back in range(1, history + 2):
            day = (now - timedelta(days=back)).date()
            key = day.isoformat()
            if key in have or fetched >= 3:
                continue
            url = WIKI_TOP.format(project=project, y=day.year, m=day.month, d=day.day)
            try:
                rows = parse_wiki_top(self.client.get(url).json())
            except FetchError as exc:
                if "404" in str(exc):  # o günün verisi henüz yayımlanmadı
                    continue
                raise
            fetched += 1
            with self.Session.begin() as s:
                for article, views, rank in rows:
                    s.merge(WikiTopView(day=key, article=article, views=views, rank=rank))
            st.wiki_days.append(key)
        cutoff = (now - timedelta(days=history + 3)).date().isoformat()
        with self.Session.begin() as s:
            s.execute(delete(WikiTopView).where(WikiTopView.day < cutoff))
