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
