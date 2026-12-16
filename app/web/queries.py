"""Sitenin okuma sorguları (yalnızca okuma; yazma işleri toplayıcıda)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from ..db import (ArticleRow, EventRow, PopularItem, Report, SourceStatus, TrendInterest, TrendingSearch,
                  WikiTopView)
from ..repository import sort_time
from ..timeutil import utcnow


def latest_report(s: Session) -> Report | None:
    return s.scalars(select(Report).order_by(Report.date.desc()).limit(1)).first()


def report_dates(s: Session, limit: int = 90) -> list[tuple[str, bool, int]]:
    """(tarih, Claude ile mi, madde sayısı) — en yeniden eskiye."""
    rows = s.scalars(select(Report).order_by(Report.date.desc()).limit(limit))
    return [(r.date, r.llm, len((r.data or {}).get("items", []))) for r in rows]


def live_events(s: Session, hours: float = 6, limit: int = 15, now: datetime | None = None) -> list[EventRow]:
    since = (now or utcnow()) - timedelta(hours=hours)
    q = (select(EventRow).where(EventRow.last_seen >= since).order_by(EventRow.score.desc(), EventRow.last_seen.desc())
         .limit(limit))
    return list(s.scalars(q))


def event_articles(s: Session, event_id: int) -> list[ArticleRow]:
    q = select(ArticleRow).where(ArticleRow.event_id == event_id, ArticleRow.is_noise.is_(False)).order_by(sort_time())
    return list(s.scalars(q))


def ticker_events(s: Session, ticker: str, days: int = 30, limit: int = 100) -> list[EventRow]:
    """Hisse koduna ait olaylar. JSON listesi metin olarak aranır (SQLite ve Postgres'te çalışır)."""
    since = utcnow() - timedelta(days=days)
    q = (select(EventRow).where(EventRow.last_seen >= since, cast(EventRow.tickers, String).like(f'%"{ticker}"%'))
         .order_by(EventRow.last_seen.desc()).limit(limit))
    return [e for e in s.scalars(q) if ticker in (e.tickers or [])]


def ticker_reports(s: Session, ticker: str, limit: int = 30) -> list[tuple[str, dict]]:
    """Hissenin geçtiği rapor maddeleri: [(tarih, madde)]."""
    out = []
    q = select(Report).where(cast(Report.data, String).like(f'%"{ticker}"%')).order_by(Report.date.desc()).limit(limit)
    for r in s.scalars(q):
        for it in (r.data or {}).get("items", []):
            if ticker in it.get("tickers", []):
                out.append((r.date, it))
    return out


def source_health(s: Session) -> tuple[dict[str, SourceStatus], dict[str, int], dict[str, int], dict[str, datetime]]:
    since = utcnow() - timedelta(hours=24)
    statuses = {st.source_id: st for st in s.scalars(select(SourceStatus))}
    total = dict(s.execute(select(ArticleRow.source, func.count()).group_by(ArticleRow.source)).all())
    last24 = dict(s.execute(select(ArticleRow.source, func.count()).where(ArticleRow.fetched_at >= since)
                            .group_by(ArticleRow.source)).all())
    newest = dict(s.execute(select(ArticleRow.source, func.max(sort_time())).group_by(ArticleRow.source)).all())
    return statuses, total, last24, newest


def signal_health(s: Session) -> list[dict]:
    """Dış sinyallerin son güncellenme zamanları."""
    trend = s.scalar(select(func.max(TrendingSearch.last_seen)))
    trend_n = s.scalar(select(func.count()).select_from(TrendingSearch).where(
        TrendingSearch.last_seen >= utcnow() - timedelta(hours=24)))
    interest = s.scalar(select(func.max(TrendInterest.fetched_at)))
    interest_n = s.scalar(select(func.count()).select_from(TrendInterest))
    pop = s.scalar(select(func.max(PopularItem.last_seen)))
    pop_n = s.scalar(select(func.count()).select_from(PopularItem).where(
        PopularItem.last_seen >= utcnow() - timedelta(hours=24)))
    wiki_day = s.scalar(select(func.max(WikiTopView.day)))
    wiki_days = s.scalar(select(func.count(func.distinct(WikiTopView.day))))
    return [
        {"name": "Google Trends: yükselen aramalar", "at": trend, "detail": f"son 24 saatte {trend_n or 0} arama"},
        {"name": "Google Trends: ilgi sıçraması", "at": interest, "detail": f"{interest_n or 0} anahtar kelime"},
        {"name": "En çok okunanlar", "at": pop, "detail": f"son 24 saatte {pop_n or 0} haber"},
        {"name": "Vikipedi görüntülenmeleri", "at": None, "day": wiki_day,
         "detail": f"son gün {wiki_day or '—'}, {wiki_days or 0} günlük geçmiş"},
    ]
