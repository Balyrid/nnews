"""Önbellekteki dış sinyal verilerini olaylarla eşleştirip 0-1 aralığında değer üretir.

Ağa çıkmaz; yalnızca veritabanındaki `trending_searches`, `trend_interest`, `popular_items`
ve `wiki_top_views` tablolarını okur. Her sinyal `{"value": float, "detail": {...}}` döndürür;
ayrıntı, sitedeki "Neden üst sırada?" kutusunda gösterilir.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ArticleRow, EventRow, PopularItem, TrendInterest, TrendingSearch, WikiTopView
from ..textfeat import STOPWORDS, fold, key_terms, normalize_title, overlap
from .text import DocFreq, signal_tokens


@dataclass
class EventText:
    titles: list[str]
    urls: set[str]
    source_titles: set[tuple[str, str]]  # (kaynak, normalize başlık)
    tokens: frozenset[str]
    words: frozenset[str]  # eksiz (kesilmemiş) belirteçler: özel isim eşleşmesi için
    title_words: list[frozenset[str]]
    title_terms: list[frozenset[str]]
    tickers: list[str]


_DATE_PAGE = re.compile(r"^\d{1,2}_(ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik)$|^\d{4}$")


# Bir aramayı ayırt etmeyen sözler (katlanmış, ilk 5 harf): "satın alıyor", "ne zaman", "31 aralık yarım gün mü"
_GENERIC = frozenset(w[:5] for w in STOPWORDS) | frozenset("""
satin aliyo aldi alaca alim alimi satis satti zaman hangi kac kim kimdi nerede nasil mi mu tarih tarihi
haber sonuc durum yarim yari tatil tatili bugun yarin dun hakki geldi geliy verdi veriy yapti yapil turki sirke
sirket gunde takvi fiyat
""".split())


def specific(tokens: frozenset[str]) -> frozenset[str]:
    """Yalnızca konuyu gerçekten belirten sözler: sayılar ve genel sözler çıkar."""
    return frozenset(t for t in tokens if t[:5] not in _GENERIC and not t.isdigit())


def mentions(keyword: frozenset[str], title: frozenset[str], exact: bool) -> bool:
    """İzlenen kelime başlıkta geçiyor mu? Kısa ek kabul edilir (benzin → benzine); `exact` ise edilmez (altın ≠ altında)."""
    def hit(k: str) -> bool:
        return k in title or (not exact and any(w.startswith(k) and len(w) - len(k) <= 3 for w in title))
    return bool(keyword) and all(hit(k) for k in keyword)


def _is_code(tok: str) -> bool:
    """F35, G20, A321 gibi harf+rakam kodları: tek başına ayırt edicidir."""
    return len(tok) >= 3 and any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok)


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


class SignalComputer:
    def __init__(self, s: Session, cfg: dict, now: datetime, window_hours: float = 36) -> None:
        self.s = s
        self.cfg = cfg
        self.now = now
        since = (now - timedelta(hours=window_hours)).replace(tzinfo=None)
        self.df = DocFreq(s.scalars(select(ArticleRow.title).where(ArticleRow.fetched_at >= since)))
        self._load_trending()
        self._load_interest()
        self._load_popular()
        self._load_wiki()
        self._available = self.available()

    # ----------------------------------------------------------- yükleme
    def _load_trending(self) -> None:
        g = self.cfg.get("google_trends", {}) or {}
        self.trending = []
        if not g.get("enabled", True):
            return
        since = (self.now - timedelta(hours=float(g.get("trending_lookback_hours", 24)))).replace(tzinfo=None)
        for r in self.s.scalars(select(TrendingSearch).where(TrendingSearch.last_seen >= since)):
            toks = signal_tokens(r.keyword)
            if specific(toks):
                self.trending.append((r, toks, [specific(key_terms(t)) for t in r.news_titles or []]))

    def _load_interest(self) -> None:
        g = self.cfg.get("google_trends", {}) or {}
        self.interest = {}
        if g.get("enabled", True):
            fresh = self.now - timedelta(hours=float(g.get("interest_max_age_hours", 12)))
            self.interest = {r.keyword: r for r in self.s.scalars(select(TrendInterest))
                             if r.ratio is not None and r.fetched_at >= fresh}

    def _load_popular(self) -> None:
        p = self.cfg.get("en_cok_okunan", {}) or {}
        self.pop_by_url: dict[str, PopularItem] = {}
        self.pop_by_title: dict[tuple[str, str], PopularItem] = {}
        if not p.get("enabled", True):
            return
        since = (self.now - timedelta(hours=float(p.get("lookback_hours", 24)))).replace(tzinfo=None)
        for r in self.s.scalars(select(PopularItem).where(PopularItem.last_seen >= since)):
            self.pop_by_url[r.url] = r
            if r.title:
                self.pop_by_title[(r.source, normalize_title(r.title))] = r

    def _load_wiki(self) -> None:
        w = self.cfg.get("wikipedia", {}) or {}
        self.wiki_day = None
        self.wiki_pages: list[tuple[str, int, frozenset[str]]] = []
        self.wiki_hist: dict[str, list[int]] = defaultdict(list)
        self.wiki_floor: dict[str, int] = {}
        if not w.get("enabled", True):
            return
        ignore = {fold(t) for t in w.get("ignore_titles") or []}
        days = sorted(set(self.s.scalars(select(WikiTopView.day))), reverse=True)
        if not days:
            return
        self.wiki_day = days[0]
        prev = days[1:1 + int(w.get("history_days", 7))]
        for r in self.s.scalars(select(WikiTopView).where(WikiTopView.day.in_([self.wiki_day, *prev]))):
            if ":" in r.article or fold(r.article) in ignore:
                continue
            if r.day == self.wiki_day:
                if not _DATE_PAGE.match(fold(r.article)):
                    name = re.sub(r"\(.*?\)", "", r.article.replace("_", " "))  # "Koç_Holding_(şirket)"
                    self.wiki_pages.append((r.article, r.views, signal_tokens(name, stem=0)))
            else:
                self.wiki_hist[r.article].append(r.views)
        for d in prev:
            low = min(self.s.scalars(select(WikiTopView.views).where(WikiTopView.day == d)), default=0)
            self.wiki_floor[d] = low
        self.wiki_prev_days = prev

    # ------------------------------------------------------------- olay
    def event_text(self, ev: EventRow, members: list[ArticleRow]) -> EventText:
        titles = [a.title for a in members] or [ev.title]
        toks = set(signal_tokens(ev.title))
        for a in members:
            toks |= signal_tokens(a.title)
        title_words = [signal_tokens(t, stem=0) for t in titles]
        return EventText(
            words=frozenset().union(*title_words),
            title_words=title_words,
            titles=titles,
            urls={a.url for a in members},
            source_titles={(a.source, normalize_title(a.title)) for a in members},
            tokens=frozenset(toks),
            title_terms=[specific(key_terms(t)) for t in titles],
            tickers=list(ev.tickers or []),
        )

    def available(self) -> set[str]:
        """Verisi önbellekte olan sinyaller. Bunlarda eşleşmeyen olay 0 alır (eksik sayılmaz);
        verisi hiç olmayan sinyal ise puanlamada ağırlığı diğerlerine dağıtılarak atlanır."""
        out = set()
        if self.trending or self.interest:
            out.add("google_trends")
        if self.pop_by_url:
            out.add("en_cok_okunan")
        if self.wiki_pages:
            out.add("wikipedia")
        return out

    def compute(self, et: EventText) -> dict[str, dict]:
        out = {}
        for name, fn in (("google_trends", self.google_trends), ("en_cok_okunan", self.en_cok_okunan),
                         ("wikipedia", self.wikipedia)):
            if name not in self._available:
                continue
            out[name] = fn(et) or {"value": 0.0, "detail": {}}
        return out

    def _matches(self, kw_tokens: frozenset[str], et: EventText, min_frac: float, max_df: float) -> float:
        """Arama kelimelerinin olay metninde geçme oranı; tek ve sıradan kelime eşleşmesi sayılmaz."""
        hit = kw_tokens & et.tokens
        frac = len(hit) / len(kw_tokens)
        if frac < min_frac:
            return 0.0
        hit = specific(hit)
        if len(hit) >= 2 or self.df.distinctive(hit, max_df):
            return frac
        return 0.0

    def google_trends(self, et: EventText) -> dict | None:
        g = self.cfg.get("google_trends", {}) or {}
        if not g.get("enabled", True):
            return None
        min_frac = float(g.get("min_term_match", 0.6))
        max_df = float(g.get("max_token_df", 0.03))
        exact = set(g.get("exact_keywords") or [])
        best: dict | None = None
        for row, toks, news_terms in self.trending:
            frac = self._matches(toks, et, min_frac, max_df)
            # Aramanın kendisi haberde geçmiyorsa, başlıkların benzemesi tek başına yetmez
            strong = bool(self.df.distinctive(specific(toks & et.tokens), max_df)) and any(
                len(nt & tt) >= 2 and overlap(nt, tt) >= 0.5 for nt in news_terms for tt in et.title_terms)
            if not frac and not strong:
                continue
            vol = _clip(math.log10(max(row.traffic, 10)) / 5)  # 100+ → 0.4, 10K+ → 0.8, 100K+ → 1
            val = vol * (1.0 if strong else frac)
            if best is None or val > best["value"]:
                best = {"value": round(val, 4), "detail": {
                    "tur": "trend_arama", "arama": row.keyword, "trafik": row.traffic,
                    "haber_eslesmesi": strong}}
        for kw, row in self.interest.items():
            if kw.isupper() and len(kw) >= 4 and kw != "BIST":  # hisse kodu: yalnızca olayın hisseleriyle
                if kw not in et.tickers:
                    continue
            else:
                kt = signal_tokens(kw, stem=0)
                share = sum(mentions(kt, tw, kw in exact) for tw in et.title_words) / len(et.title_words)
                if share < 0.5:
                    continue
            val = _clip((row.ratio - 1) / 2)  # ilgi 1x → 0, 2x → 0.5, ≥3x → 1
            if val > 0 and (best is None or val > best["value"]):
                best = {"value": round(val, 4), "detail": {
                    "tur": "ilgi_sicramasi", "kelime": kw, "oran": round(row.ratio, 2)}}
        return best

    def en_cok_okunan(self, et: EventText) -> dict | None:
        if not (self.cfg.get("en_cok_okunan", {}) or {}).get("enabled", True):
            return None
        hits: dict[str, PopularItem] = {}
        for u in et.urls:
            if (r := self.pop_by_url.get(u)) is not None:
                hits[r.id] = r
        for st in et.source_titles:
            if (r := self.pop_by_title.get(st)) is not None:
                hits[r.id] = r
        if not hits:
            return None
        miss = 1.0
        for r in hits.values():
            pos = (r.best_rank - 1) / (r.list_size - 1) if r.list_size > 1 else 0.0
            miss *= 1 - 0.6 * (1 - 0.5 * pos)  # 1. sıra 0.6; listenin sonu 0.3; birden çok liste birikir
        return {"value": round(1 - miss, 4), "detail": {
            "listeler": sorted({f"{r.source} #{r.best_rank}" for r in hits.values()})}}

    def wikipedia(self, et: EventText) -> dict | None:
        w = self.cfg.get("wikipedia", {}) or {}
        if not w.get("enabled", True) or not self.wiki_day:
            return None
        max_df = float(w.get("max_token_df", 0.03))
        min_ratio = float(w.get("min_spike_ratio", 2.0))
        best = None
        for article, views, words in self.wiki_pages:
            if not words:
                continue
            codes = {t for t in words if _is_code(t)} & et.words
            if not codes:
                if not words <= et.words or not self.df.distinctive(signal_tokens(" ".join(words)), max_df):
                    continue
            hist = self.wiki_hist.get(article, [])
            if self.wiki_prev_days:
                # Önceki günlerde listede yoksa o günün en düşük görüntülenmesi üst sınır olarak alınır
                base = (sum(hist) + sum(self.wiki_floor[d] for d in self.wiki_prev_days[len(hist):])) \
                    / len(self.wiki_prev_days)
                ratio = views / max(base, 1)
                if ratio < min_ratio:
                    continue
                val = _clip(math.log2(ratio) / 3)  # 2x → 0.33, 4x → 0.67, ≥8x → 1
                detail = {"sayfa": article, "gun": self.wiki_day, "goruntulenme": views, "sicrama": round(ratio, 2)}
            else:  # geçmiş yok: yalnızca listeye girmiş olmasından yarım puan
                val = 0.5 * _clip(math.log10(views) / 4.5)
                detail = {"sayfa": article, "gun": self.wiki_day, "goruntulenme": views}
            if best is None or val > best["value"]:
                best = {"value": round(val, 4), "detail": detail}
        return best


def compute_signals(s: Session, events: list[EventRow], cfg: dict, now: datetime) -> dict[int, dict]:
    """Verilen olaylar için sinyal sözlüğü: {event_id: {sinyal: {value, detail}}}."""
    if not events:
        return {}
    comp = SignalComputer(s, cfg, now)
    members: dict[int, list[ArticleRow]] = defaultdict(list)
    ids = [e.id for e in events]
    for i in range(0, len(ids), 500):
        q = select(ArticleRow).where(ArticleRow.event_id.in_(ids[i:i + 500]), ArticleRow.is_noise.is_(False))
        for a in s.scalars(q):
            members[a.event_id].append(a)
    out = {ev.id: comp.compute(comp.event_text(ev, members[ev.id])) for ev in events}
    _add_site_clicks(s, out, cfg.get("site_tiklanma", {}) or {}, now)
    return out


def _add_site_clicks(s: Session, out: dict[int, dict], c: dict, now: datetime) -> None:
    """Sitedeki çerezsiz tıklamalar: olay sayfası açılışı + kaynağa çıkış. Site toplamda yeterince
    tıklanmıyorsa (yeni kurulum) sinyal hesaba katılmaz, birkaç tıklama sıralamayı oynatmasın."""
    if not c.get("enabled", True):
        return
    from ..clicks import event_clicks

    clicks = event_clicks(s, now - timedelta(hours=float(c.get("lookback_hours", 24))))
    if sum(clicks.values()) < int(c.get("min_total", 20)):
        return
    cap = float(c.get("cap", 50))
    for eid, sig in out.items():
        n = clicks.get(eid, 0)
        sig["site_tiklanma"] = {"value": round(min(1.0, math.log1p(n) / math.log1p(cap)), 4),
                                "detail": {"tiklama": n} if n else {}}
