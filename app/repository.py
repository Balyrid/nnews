"""Veritabanı işlemleri."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .article import Article
from .db import ArticleRow, EventRow, SourceStatus
from .normalize import is_web_url
from .timeutil import utcnow

log = logging.getLogger(__name__)


def save_articles(session: Session, articles: list[Article]) -> int:
    """Yeni haberleri ekler; aynı (kanonik) URL'yi tekrar eklemez. Eklenen sayısını döndürür."""
    unique: dict[str, Article] = {}
    for a in articles:
        if not is_web_url(a.url):  # javascript:, data:, hostsuz adresler sitede link olarak gösterilmez
            log.warning("[%s] geçersiz bağlantı atlandı: %.80s", a.source, a.url)
            continue
        unique.setdefault(a.id, a)
    if not unique:
        return 0
    existing = set(session.scalars(select(ArticleRow.id).where(ArticleRow.id.in_(list(unique)))))
    new = [a for a in unique.values() if a.id not in existing]
    session.add_all(
        ArticleRow(
            id=a.id,
            source=a.source,
            url=a.url,
            title=a.title,
            summary=a.summary,
            published_at=a.published_at,
            fetched_at=a.fetched_at,
            tickers=a.tickers,
            raw_categories=a.raw_categories,
        )
        for a in new
    )
    return len(new)


def sort_time():
    return func.coalesce(ArticleRow.published_at, ArticleRow.fetched_at)


def recent_articles(
    session: Session, *, limit: int = 30, source: str | None = None, hours: float | None = None
) -> list[ArticleRow]:
    q = select(ArticleRow)
    if source:
        q = q.where(ArticleRow.source == source)
    if hours:
        since: datetime = utcnow() - timedelta(hours=hours)
        q = q.where(sort_time() >= since.replace(tzinfo=None))
    return list(session.scalars(q.order_by(sort_time().desc()).limit(limit)))


def record_run(
    session: Session, source_id: str, *, ok: bool, fetched: int = 0, new: int = 0, error: str | None = None,
    duration_ms: int = 0,
) -> SourceStatus:
    st = session.get(SourceStatus, source_id) or SourceStatus(
        source_id=source_id, consecutive_failures=0, total_failures=0, total_runs=0
    )
    now = utcnow()
    st.last_run_at = now
    st.total_runs = (st.total_runs or 0) + 1
    st.last_duration_ms = duration_ms
    if ok:
        st.last_success_at = now
        st.consecutive_failures = 0
        st.last_fetched = fetched
        st.last_new = new
    else:
        st.last_error_at = now
        st.last_error = (error or "")[:2000]
        st.consecutive_failures = (st.consecutive_failures or 0) + 1
        st.total_failures = (st.total_failures or 0) + 1
    session.add(st)
    return st


def source_statuses(session: Session) -> dict[str, SourceStatus]:
    return {s.source_id: s for s in session.scalars(select(SourceStatus))}


def article_counts(session: Session) -> dict[str, int]:
    rows = session.execute(select(ArticleRow.source, func.count()).group_by(ArticleRow.source))
    return {src: n for src, n in rows}


def top_events(session: Session, *, limit: int = 20, hours: float = 24, min_sources: int = 1) -> list[EventRow]:
    since = (utcnow() - timedelta(hours=hours)).replace(tzinfo=None)
    q = (select(EventRow).where(EventRow.last_seen >= since, EventRow.n_sources >= min_sources)
         .order_by(EventRow.score.desc(), EventRow.last_seen.desc()).limit(limit))
    return list(session.scalars(q))


def event_detail(session: Session, event_id: int) -> tuple[EventRow, list[ArticleRow]] | None:
    ev = session.get(EventRow, event_id)
    if not ev:
        return None
    arts = list(session.scalars(select(ArticleRow).where(ArticleRow.event_id == event_id).order_by(sort_time())))
    return ev, arts
