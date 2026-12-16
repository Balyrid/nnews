from app.article import Article
from app.collector import collect_all, collect_source
from app.connectors import Connector
from app.repository import recent_articles, source_statuses
from tests.conftest import cfg


class FakeConnector(Connector):
    type_name = "fake"

    def __init__(self, c, client, items=None, error=None):
        super().__init__(c, client)
        self.items, self.error = items or [], error

    def fetch(self):
        if self.error:
            raise self.error
        return self.items


def art(url, title="Başlık"):
    return Article.build(source="ok", url=url, title=title)


def test_failure_is_isolated_and_recorded(client, Session):
    good = cfg("fake", id="ok")
    bad = cfg("fake", id="bad")
    collect_source(bad, client, Session, FakeConnector(bad, client, error=RuntimeError("çöktü")))
    r = collect_source(good, client, Session, FakeConnector(good, client, items=[art("https://a/1"), art("https://a/2")]))
    assert r.ok and r.new == 2
    with Session() as s:
        st = source_statuses(s)
        assert st["bad"].consecutive_failures == 1 and "çöktü" in st["bad"].last_error
        assert st["ok"].last_success_at is not None and st["ok"].last_new == 2
        assert len(recent_articles(s)) == 2


def test_duplicate_urls_not_inserted_twice(client, Session):
    c = cfg("fake", id="ok")
    items = [art("https://a/1"), art("https://a/1/?utm_source=x"), art("https://a/2")]
    r1 = collect_source(c, client, Session, FakeConnector(c, client, items=items))
    r2 = collect_source(c, client, Session, FakeConnector(c, client, items=items))
    assert (r1.new, r2.new) == (2, 0)


def test_collect_all_skips_disabled(client, Session, monkeypatch):
    calls = []
    import app.collector as col

    monkeypatch.setattr(col, "make_connector", lambda c, cl: calls.append(c.id) or FakeConnector(c, cl))
    a, b = cfg("fake", id="a"), cfg("fake", id="b")
    b.enabled = False
    collect_all([a, b], client, Session)
    assert calls == ["a"]
