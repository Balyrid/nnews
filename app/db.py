"""Veritabanı şeması (SQLAlchemy 2). SQLite varsayılan; DATABASE_URL ile Postgres'e geçilebilir."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, Index, Integer, LargeBinary, String, Text, TypeDecorator,
                        create_engine, event, inspect, text)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .settings import get_settings


class UTCDateTime(TypeDecorator):
    """Her zaman UTC saklar, okurken saat dilimi bilgili (aware) döndürür."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):  # type: ignore[override]
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):  # type: ignore[override]
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


class ArticleRow(Base):
    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source: Mapped[str] = mapped_column(String(64), index=True)
    url: Mapped[str] = mapped_column(String(1024), unique=True)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime)
    tickers: Mapped[list] = mapped_column(JSON, default=list)
    raw_categories: Mapped[list] = mapped_column(JSON, default=list)
    # Aşama 2: işleme sonuçları
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    event_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    duplicate_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_noise: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (Index("ix_articles_published_at", "published_at"),)


class ArticleEmbedding(Base):
    __tablename__ = "article_embeddings"

    article_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    model: Mapped[str] = mapped_column(String(128))
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class EventRow(Base):
    __tablename__ = "events"
    # AUTOINCREMENT: silinen (birleştirilen) olayların numaraları yeni olaylara verilmez;
    # eski rapor/paylaşım bağlantıları ve tıklama sayıları başka bir olaya kaymaz.
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text)
    rep_article_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    first_seen: Mapped[datetime] = mapped_column(UTCDateTime)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    n_articles: Mapped[int] = mapped_column(Integer, default=1)
    n_sources: Mapped[int] = mapped_column(Integer, default=1)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    tickers: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    signals: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # Aşama 3: dış sinyal ayrıntıları


class TrendingSearch(Base):
    """Google Trends 'Trending Now' (TR) aramaları."""

    __tablename__ = "trending_searches"

    id: Mapped[str] = mapped_column(String(200), primary_key=True)  # gün:katlanmış anahtar kelime
    keyword: Mapped[str] = mapped_column(Text)
    traffic: Mapped[int] = mapped_column(Integer, default=0)
    news_titles: Mapped[list] = mapped_column(JSON, default=list)
    first_seen: Mapped[datetime] = mapped_column(UTCDateTime)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class TrendInterest(Base):
    """Anahtar kelime / hisse kodu için Google Trends ilgi sıçraması."""

    __tablename__ = "trend_interest"

    keyword: Mapped[str] = mapped_column(String(64), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime)
    recent: Mapped[float] = mapped_column(Float, default=0.0)
    baseline: Mapped[float] = mapped_column(Float, default=0.0)
    ratio: Mapped[float | None] = mapped_column(Float, nullable=True)


class PopularItem(Base):
    """Kaynakların 'en çok okunan' listelerinde görülen haberler."""

    __tablename__ = "popular_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # kaynak + kanonik URL özeti
    source: Mapped[str] = mapped_column(String(64), index=True)
    url: Mapped[str] = mapped_column(String(1024), index=True)
    title: Mapped[str] = mapped_column(Text)
    best_rank: Mapped[int] = mapped_column(Integer)
    list_size: Mapped[int] = mapped_column(Integer)
    first_seen: Mapped[datetime] = mapped_column(UTCDateTime)
    last_seen: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class WikiTopView(Base):
    """TR Vikipedi'nin günlük en çok görüntülenen sayfaları (Wikimedia Pageviews API)."""

    __tablename__ = "wiki_top_views"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    article: Mapped[str] = mapped_column(String(512), primary_key=True)
    views: Mapped[int] = mapped_column(Integer)
    rank: Mapped[int] = mapped_column(Integer)


class ClickCount(Base):
    """Çerezsiz tıklama sayacı (Aşama 6): yalnızca olay × saat × tür başına toplam; kişi verisi yok."""

    __tablename__ = "click_counts"

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hour: Mapped[datetime] = mapped_column(UTCDateTime, primary_key=True)  # saat başına yuvarlanmış
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)        # out: kaynağa çıkış, view: olay sayfası
    count: Mapped[int] = mapped_column(Integer, default=0)


class Report(Base):
    """Günlük rapor (Aşama 4). `data` alanı sitede ve arşivde gösterilen JSON'un tamamıdır."""

    __tablename__ = "reports"

    date: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD (İstanbul)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    model: Mapped[str] = mapped_column(String(64), default="")
    llm: Mapped[bool] = mapped_column(Boolean, default=False)
    data: Mapped[dict] = mapped_column(JSON)


class KnownTicker(Base):
    """KAP bildirimlerinden öğrenilen hisse kodları (sözlükte olmayanlar)."""

    __tablename__ = "known_tickers"

    ticker: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    learned_at: Mapped[datetime] = mapped_column(UTCDateTime)


class SourceStatus(Base):
    __tablename__ = "source_status"

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    total_failures: Mapped[int] = mapped_column(Integer, default=0)
    total_runs: Mapped[int] = mapped_column(Integer, default=0)
    last_fetched: Mapped[int] = mapped_column(Integer, default=0)
    last_new: Mapped[int] = mapped_column(Integer, default=0)
    last_duration_ms: Mapped[int] = mapped_column(Integer, default=0)


_engine: Engine | None = None
_Session: sessionmaker[Session] | None = None


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite:///"):
        from pathlib import Path

        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"timeout": 30} if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(conn, _):  # pragma: no cover - basit ayar
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

    return engine


def init_db(url: str | None = None) -> sessionmaker[Session]:
    global _engine, _Session
    _engine = make_engine(url or get_settings().database_url)
    _ensure_event_autoincrement(_engine)
    Base.metadata.create_all(_engine)
    _add_missing_columns(_engine)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    return _Session


def session_factory() -> sessionmaker[Session]:
    return _Session or init_db()


def _ensure_event_autoincrement(engine: Engine) -> None:
    """Eski SQLite veritabanlarında `events` tablosunu AUTOINCREMENT ile yeniden kurar (numaralar korunur).

    Toplayıcı ve site aynı anda başlarsa göç bir kez yapılsın diye BEGIN IMMEDIATE ile kilitlenir."""
    if engine.dialect.name != "sqlite":
        return
    from sqlalchemy.schema import CreateIndex, CreateTable

    table = EventRow.__table__
    raw = engine.raw_connection()
    try:
        con = raw.driver_connection
        old_level = con.isolation_level
        con.isolation_level = None  # BEGIN/COMMIT elle
        cur = con.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            row = cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='events'").fetchone()
            if row is None or "AUTOINCREMENT" in row[0].upper():
                cur.execute("COMMIT")
                return
            cols = [r[1] for r in cur.execute("PRAGMA table_info(events)")]
            for (name,) in cur.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='events' "
                                       "AND sql IS NOT NULL").fetchall():
                cur.execute(f'DROP INDEX "{name}"')
            cur.execute("ALTER TABLE events RENAME TO events_old")
            cur.execute(str(CreateTable(table).compile(engine)))
            keep = [c for c in cols if c in table.c]
            col_sql = ", ".join(f'"{c}"' for c in keep)
            cur.execute(f"INSERT INTO events ({col_sql}) SELECT {col_sql} FROM events_old")
            cur.execute("DROP TABLE events_old")
            for idx in table.indexes:
                cur.execute(str(CreateIndex(idx).compile(engine)))
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            con.isolation_level = old_level
    finally:
        raw.close()


def _add_missing_columns(engine: Engine) -> None:
    """Basit şema göçü: modelde olup tabloda olmayan sütunları ekler (yeni aşamalar için)."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                coltype = col.type.compile(dialect=engine.dialect)
                default = ""
                if isinstance(col.type, Boolean):
                    default = " DEFAULT 0" if engine.dialect.name == "sqlite" else " DEFAULT false"
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {coltype}{default}'))
            for idx in table.indexes:
                idx.create(conn, checkfirst=True)
