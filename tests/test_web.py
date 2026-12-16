"""Aşama 5: web sayfaları (FastAPI TestClient, geçici veritabanı)."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import ArticleRow, EventRow, Report, SourceStatus
from app.timeutil import utcnow
from app.web import create_app
from app.web.format import ondalik, sinyal_aciklama, uzun_tarih

NOW = utcnow()
BREAKDOWN = {
    "kaynak_sayisi": {"ham": 3, "deger": 0.77, "agirlik": 0.42, "katki": 32.6},
    "google_trends": {"ham": {"tur": "trend_arama", "arama": "savaş uçağı", "trafik": 2000}, "deger": 0.66,
                      "agirlik": 0.16, "katki": 10.4},
    "en_cok_okunan": {"ham": {}, "deger": 0.0, "agirlik": 0.16, "katki": 0.0},
    "tazelik": {"ham": 1.05, "deger": 0.92, "agirlik": 0.21, "katki": 19.2},
}


@pytest.fixture
def client(Session):
    with Session.begin() as s:
        s.add(EventRow(id=82, title="Trump: F-35'ler Türkiye'ye gönderilmeye hazır", first_seen=NOW - timedelta(hours=3),
                       last_seen=NOW - timedelta(hours=1), created_at=NOW, updated_at=NOW, n_articles=2, n_sources=2,
                       sources=["cnbce", "bloomberght"], tickers=["ASELS"], score=62.2, score_breakdown=BREAKDOWN))
        s.add(ArticleRow(id="a1", source="cnbce", url="https://www.cnbce.com/x-h1", title="G20'de F-35 mesajı",
                         summary="Kısa giriş.", published_at=NOW - timedelta(hours=3), fetched_at=NOW, event_id=82))
        s.add(ArticleRow(id="a2", source="bloomberght", url="https://www.bloomberght.com/y-2", title="Trump: F-35'ler hazır",
                         published_at=NOW - timedelta(hours=1), fetched_at=NOW, event_id=82))
        s.add(SourceStatus(source_id="cnbce", last_run_at=NOW, last_success_at=NOW, consecutive_failures=0,
                           total_failures=0, total_runs=3, last_fetched=10, last_new=2, last_duration_ms=100))
        s.add(SourceStatus(source_id="ekonomim", last_run_at=NOW, last_error_at=NOW, last_error="HTTP 503 Service Unavailable",
                           consecutive_failures=2, total_failures=2, total_runs=5, last_fetched=0, last_new=0,
                           last_duration_ms=100))
        data = {
            "date": "2026-12-16", "window": {"start": "2026-12-15T08:00+03:00", "end": "2026-12-16T08:00+03:00"},
            "created_at": "2026-12-16T08:01:00+03:00",
            "generator": {"llm": True, "model": "claude-opus-5-5", "usage": None, "error": None},
            "summary": "Fed'den sıkılaşma mesajı günün ana gündemiydi.",
            "items": [{"rank": 1, "event_ids": [82], "title": "ABD'den Türkiye'ye F-35 mesajı", "summary": "Trump açıkladı.",
                       "why": "Savunma hisselerini etkileyebilir.", "tickers": ["ASELS"], "score": 62.2, "n_sources": 2,
                       "score_breakdown": BREAKDOWN, "llm": True,
                       "sources": [{"source": "cnbce", "source_name": "CNBC-e", "title": "G20'de F-35 mesajı",
                                    "url": "https://www.cnbce.com/x-h1", "published_at": "2026-12-15T18:07+03:00"}]}],
        }
        s.add(Report(date="2026-12-16", created_at=NOW, model="claude-opus-5-5", llm=True, data=data))
    return TestClient(create_app(Session))


def test_home_shows_report_and_live(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert "16 Aralık 2026 Çarşamba" in html
    assert "sıkılaşma mesajı günün ana gündemiydi" in html and "Neden önemli?" in html
    assert 'href="https://www.cnbce.com/x-h1"' in html and 'href="/hisse/ASELS"' in html
    assert "Şu an öne çıkanlar" in html and 'href="/olay/82"' in html
    assert "set-cookie" not in r.headers


def test_report_and_archive(client):
    assert client.get("/rapor/2026-12-16").status_code == 200
    r = client.get("/rapor/2026-12-01")
    assert r.status_code == 404 and "için rapor yok" in r.text
    r = client.get("/arsiv?tarih=2026-12-16", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/rapor/2026-12-16"
    assert "16 Aralık 2026" in client.get("/arsiv").text


def test_event_page_explains_score(client):
    html = client.get("/olay/82").text
    assert "Neden üst sırada?" in html
    assert "3 farklı kaynak yazdı" in html
    assert "“savaş uçağı” (2.000+ arama)" in html
    assert "32,6" in html and "62,2" in html
    assert "son haber 1 saat önce" in html
    assert 'href="https://www.bloomberght.com/y-2"' in html
    assert client.get("/olay/999").status_code == 404


def test_ticker_page(client):
    html = client.get("/hisse/ASELS").text
    assert "Aselsan" in html and "/olay/82" in html and "Günlük raporlarda" in html
    r = client.get("/hisse/asels", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/hisse/ASELS"
    assert client.get("/hisse?kod=thyao", follow_redirects=False).headers["location"] == "/hisse/THYAO"
    assert client.get("/hisse/ZZZZZ").status_code == 404


def test_admin_lists_failures_first(client):
    html = client.get("/yonetim").text
    assert html.index("ekonomim") < html.index("CNBC-e")
    assert "HTTP 503" in html and "kapalı" in html


def test_admin_password(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "gizli")
    assert client.get("/yonetim").status_code == 401
    assert client.get("/yonetim", auth=("admin", "gizli")).status_code == 200


def test_live_fragment_and_api(client):
    assert 'href="/olay/82"' in client.get("/parca/canli").text
    data = client.get("/api/canli").json()
    assert data[0]["id"] == 82 and data[0]["url"] == "/olay/82"
    assert client.get("/api/rapor/2026-12-16").json()["items"][0]["title"].startswith("ABD")
    assert client.get("/api/rapor/2020-01-01").status_code == 404


def test_static_and_404(client):
    assert client.get("/static/site.css").status_code == 200
    assert client.get("/static/fonts/ibm-plex-sans-latin-ext-400-normal.woff2").status_code == 200
    r = client.get("/boyle-bir-sayfa-yok")
    assert r.status_code == 404 and "Bulunamadı" in r.text


def test_format_helpers():
    assert uzun_tarih("2026-12-16") == "16 Aralık 2026 Çarşamba"
    assert ondalik(32.6) == "32,6"
    assert sinyal_aciklama("wikipedia", {"ham": {"sayfa": "G20", "sicrama": 4.83}, "deger": 0.7}) \
        == "Vikipedi'de “G20” sayfası olağanın 4,8 katı okundu"
    assert sinyal_aciklama("google_trends", {"ham": {}, "deger": 0}) == "eşleşme yok"
