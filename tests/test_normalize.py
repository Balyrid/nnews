from datetime import datetime, timezone

from app.article import Article
from app.normalize import canonicalize_url, clean_text, truncate
from app.timeutil import parse_datetime, to_ist


def test_canonicalize_strips_tracking_and_fragment():
    a = canonicalize_url("HTTPS://WWW.Example.com:443/haber/x/?utm_source=tw&b=2&a=1#yorumlar")
    assert a == "https://www.example.com/haber/x?a=1&b=2"


def test_canonicalize_same_article_variants_equal():
    v = [
        "https://www.cnbce.com/borsa/haber-h1",
        "https://www.cnbce.com/borsa/haber-h1/",
        "https://www.cnbce.com/borsa/haber-h1?utm_medium=rss",
        "https://www.cnbce.com/borsa/haber-h1/amp",
    ]
    assert len({canonicalize_url(x) for x in v}) == 1


def test_clean_text():
    assert clean_text("<p>Fitch&#8217;ten &amp;amp; <b>not</b></p>") == "Fitch’ten & not"
    assert clean_text(None) == ""


def test_truncate_on_word_boundary():
    t = truncate("bir iki üç dört beş", 10)
    assert t.endswith("…") and len(t) <= 11 and "dö" not in t


def test_parse_datetime_variants():
    utc = timezone.utc
    assert parse_datetime("Wed, 16 Dec 2026 10:46:00 +0300") == datetime(2026, 12, 16, 7, 46, tzinfo=utc)
    assert parse_datetime("2026-12-16 07:43:19") == datetime(2026, 12, 16, 7, 43, 19, tzinfo=utc)
    assert parse_datetime("2026-12-16T10:00:00", "Europe/Istanbul") == datetime(2026, 12, 16, 7, tzinfo=utc)
    assert parse_datetime("geçersiz") is None


def test_to_ist():
    assert to_ist(datetime(2026, 12, 16, 7, 0, tzinfo=timezone.utc)).hour == 10


def test_article_build_drops_summary_equal_to_title():
    a = Article.build(source="s", url="https://x.com/a", title="Aynı", summary="<p>Aynı</p>")
    assert a.summary == "" and len(a.id) == 16


def test_non_web_urls_are_not_stored(Session):
    from app.article import Article
    from app.db import ArticleRow
    from app.normalize import is_web_url
    from app.repository import save_articles

    assert is_web_url("https://www.cnbce.com/x") and not is_web_url("javascript:alert(1)")
    assert not is_web_url("data:text/html,x") and not is_web_url("https:///yol")
    arts = [Article.build(source="t", url=u, title="Başlık")
            for u in ("javascript:alert(document.domain)", "https://ok.example/haber")]
    with Session.begin() as s:
        assert save_articles(s, arts) == 1
    with Session() as s:
        assert [a.url for a in s.query(ArticleRow)] == ["https://ok.example/haber"]
