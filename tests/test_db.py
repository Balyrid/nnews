import sqlite3

from sqlalchemy import inspect

from app.db import init_db


def test_old_schema_gets_new_columns(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE articles (id VARCHAR(32) PRIMARY KEY, source VARCHAR(64), url VARCHAR(1024) UNIQUE,
        title TEXT, summary TEXT, published_at DATETIME, fetched_at DATETIME, tickers JSON, raw_categories JSON)""")
    con.execute("INSERT INTO articles (id, source, url, title, summary, fetched_at, tickers, raw_categories) "
                "VALUES ('x', 's', 'u', 't', '', '2026-12-16 07:00:00', '[]', '[]')")
    con.commit()
    con.close()
    Session = init_db(f"sqlite:///{path}")
    cols = {c["name"] for c in inspect(Session.kw["bind"]).get_columns("articles")}
    assert {"event_id", "processed_at", "duplicate_of", "is_noise"} <= cols
    with Session() as s:
        from app.db import ArticleRow
        row = s.get(ArticleRow, "x")
        assert row.is_noise is False and row.event_id is None


def test_event_ids_not_reused_and_old_db_migrated(tmp_path):
    import sqlite3

    from app.db import EventRow, init_db
    from app.timeutil import utcnow

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)  # Aşama 1-6 öncesi şema: AUTOINCREMENT yok
    con.executescript("""
        CREATE TABLE events (id INTEGER NOT NULL, title TEXT NOT NULL, rep_article_id VARCHAR(32),
            first_seen DATETIME NOT NULL, last_seen DATETIME NOT NULL, created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL, n_articles INTEGER NOT NULL, n_sources INTEGER NOT NULL,
            sources JSON, tickers JSON, score FLOAT NOT NULL, score_breakdown JSON, PRIMARY KEY (id));
        CREATE INDEX ix_events_last_seen ON events (last_seen);
        INSERT INTO events VALUES (1,'a',NULL,'2026-12-16 08:00:00','2026-12-16 08:00:00','2026-12-16 08:00:00',
            '2026-12-16 08:00:00',1,1,'[]','[]',10.0,'{}');
        INSERT INTO events VALUES (7,'b',NULL,'2026-12-16 08:00:00','2026-12-16 08:00:00','2026-12-16 08:00:00',
            '2026-12-16 08:00:00',1,1,'[]','[]',20.0,'{}');
    """)
    con.close()
    Session = init_db(f"sqlite:///{path}")
    init_db(f"sqlite:///{path}")  # ikinci açılış: göç tekrarlanmaz
    with Session.begin() as s:
        assert {e.id: e.title for e in s.query(EventRow)} == {1: "a", 7: "b"}
        s.delete(s.get(EventRow, 7))
    now = utcnow()
    with Session.begin() as s:
        ev = EventRow(title="c", first_seen=now, last_seen=now, created_at=now, updated_at=now)
        s.add(ev)
        s.flush()
        assert ev.id == 8  # 7 silindi ama yeniden verilmedi
    sql = sqlite3.connect(path).execute("SELECT sql FROM sqlite_master WHERE name='events'").fetchone()[0]
    assert "AUTOINCREMENT" in sql
