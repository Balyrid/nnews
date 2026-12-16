"""Gerçek yanıtlardan alınmış fixture'larla connector testleri."""
import json
from datetime import datetime, timezone

import httpx
import pytest
import respx

from app.connectors.matriks import MatriksHtmlConnector
from app.connectors.rss import RssConnector
from app.connectors.wp_json import WordPressJsonConnector
from app.connectors.x_api import XApiConnector
from app.http import FetchError
from tests.conftest import cfg, fixture_bytes


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_investing_rss_naive_dates_are_utc(client):
    c = RssConnector(cfg("rss", id="investing", naive_timezone="UTC"), client)
    arts = c.parse(fixture_bytes("investing_news.rss"))
    assert len(arts) == 5
    a = arts[0]
    assert a.source == "investing"
    assert a.title.startswith("Siber saldırının ardından Woolworths")
    assert a.url.startswith("https://tr.investing.com/news/")
    assert a.published_at == utc(2026, 12, 16, 7, 43, 19)
    assert a.summary == ""  # Investing beslemesinde özet yok


def test_cnbce_rss_entities_and_offset(client):
    arts = RssConnector(cfg("rss", id="cnbce"), client).parse(fixture_bytes("cnbce.rss"))
    assert len(arts) == 5
    assert all("&#039;" not in a.title for a in arts)
    assert any("'" in a.title for a in arts)  # HTML varlığı çözülmüş
    # "+0300" saat dilimli tarih UTC'ye çevrilmiş olmalı
    assert all(a.published_at.tzinfo is not None for a in arts)
    assert arts[0].published_at.utcoffset().total_seconds() == 0


def test_ekonomim_rss_summary_is_clean_and_short(client):
    arts = RssConnector(cfg("rss", id="ekonomim"), client).parse(fixture_bytes("ekonomim.rss"))
    assert len(arts) == 5
    for a in arts:
        assert "<" not in a.summary and "img" not in a.summary
        assert len(a.summary) <= 301
    assert arts[0].title == "İngiltere’de enflasyon kasımda yüzde 3,6’da sabit kaldı"
    assert arts[0].published_at == utc(2026, 12, 16, 7, 46)


def test_bloomberght_rss(client):
    arts = RssConnector(cfg("rss", id="bloomberght"), client).parse(fixture_bytes("bloomberght.rss"))
    assert len(arts) == 5
    assert arts[0].title == "Fitch'ten Türkiye için 2027 beklentileri"
    assert arts[0].published_at == utc(2026, 12, 16, 7, 34, 14)
    assert all(a.url.startswith("https://www.bloomberght.com/") for a in arts)


def test_matriks_html_table(client):
    arts = MatriksHtmlConnector(cfg("matriks_html", id="matriks", url="x"), client).parse(
        fixture_bytes("matriks.html").decode("utf-8")
    )
    assert len(arts) == 12
    a = arts[0]
    assert a.title.startswith("ABD Dışişleri Bakanlığı: Türkiye ile F-35")
    assert a.url.startswith("https://www.matriksdata.com/website/matriks-haberler/siyasi/6982999-")
    # 16.12.2026 10:48 İstanbul = 07:48 UTC
    assert a.published_at == utc(2026, 12, 16, 7, 48)
    assert a.raw_categories == ["siyasi"]
    kap = [x for x in arts if x.title.startswith("KAP:")]
    assert kap and all("KAP" in x.raw_categories for x in kap)


def test_matriks_skip_kap(client):
    c = MatriksHtmlConnector(cfg("matriks_html", url="x", skip_kap=True), client)
    arts = c.parse(fixture_bytes("matriks.html").decode("utf-8"))
    assert arts and not any(a.title.startswith("KAP:") for a in arts)


def test_midas_wp_json(client):
    posts = json.loads(fixture_bytes("midas_ears.json"))
    arts = WordPressJsonConnector(cfg("wp_json", id="midas", url="x"), client).parse(posts)
    assert len(arts) == 5
    a = arts[0]
    assert a.title == "Garanti BBVA, yurt dışı tahvil ihracı için SPK onayı aldı"
    assert a.url.startswith("https://www.getmidas.com/midasin-kulaklari/")
    assert a.published_at.tzinfo is not None
    assert "<p>" not in a.summary and len(a.summary) <= 301
    assert all("&#8217;" not in x.title for x in arts)


@respx.mock
def test_rss_fetch_over_http(client):
    respx.get("https://example.com/rss").mock(return_value=httpx.Response(200, content=fixture_bytes("cnbce.rss")))
    arts = RssConnector(cfg("rss", feeds=["https://example.com/rss"]), client).fetch()
    assert len(arts) == 5


@respx.mock
def test_rss_one_feed_failing_others_ok(client):
    respx.get("https://example.com/a").mock(return_value=httpx.Response(500))
    respx.get("https://example.com/b").mock(return_value=httpx.Response(200, content=fixture_bytes("cnbce.rss")))
    arts = RssConnector(cfg("rss", feeds=["https://example.com/a", "https://example.com/b"]), client).fetch()
    assert len(arts) == 5


@respx.mock
def test_rss_all_feeds_failing_raises(client):
    respx.get("https://example.com/a").mock(return_value=httpx.Response(403))
    with pytest.raises(FetchError):
        RssConnector(cfg("rss", feeds=["https://example.com/a"]), client).fetch()


def test_x_api_without_token_raises(client, monkeypatch):
    monkeypatch.delenv("X_BEARER_TOKEN", raising=False)
    with pytest.raises(FetchError):
        XApiConnector(cfg("x_api", username="MatriksHaber"), client).fetch()


def test_x_api_parse(client):
    payload = {"data": [{"id": "123", "text": "BIST 100 güne yükselişle başladı", "created_at": "2026-12-16T07:00:00.000Z"}]}
    arts = XApiConnector(cfg("x_api", username="MatriksHaber"), client).parse(payload, "MatriksHaber")
    assert arts[0].url == "https://x.com/MatriksHaber/status/123"
    assert arts[0].published_at == utc(2026, 12, 16, 7)
