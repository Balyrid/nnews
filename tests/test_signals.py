"""Aşama 3 sinyalleri: ayrıştırıcılar (gerçek yanıt örnekleri), önbellek yenileme ve olay eşleştirme."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.connectors import SourceConfig
from app.db import ArticleRow, EventRow, PopularItem, TrendInterest, TrendingSearch, WikiTopView
from app.scoring import EventFacts, score_event
from app.signals.compute import compute_signals
from app.signals.refresh import (
    SignalRefresher, interest_ratio, parse_popular_html, parse_popular_rss, parse_traffic, parse_trending_rss, parse_wiki_top,
)
from app.signals.text import signal_tokens
from tests.conftest import fixture_bytes

NOW = datetime(2026, 12, 16, 9, tzinfo=timezone.utc)

CFG = {
    "google_trends": {"enabled": True, "trending_rss": "https://trends.google.com/trending/rss?geo=TR",
                      "keywords": ["altın", "dolar"], "max_tickers": 5, "recent_hours": 2,
                      "interest_refresh_minutes": 120, "min_term_match": 0.6, "max_token_df": 0.3,
                      "exact_keywords": ["altın"]},
    "en_cok_okunan": {"enabled": True, "lookback_hours": 24},
    "wikipedia": {"enabled": True, "project": "tr.wikipedia", "history_days": 3, "max_token_df": 0.3,
                  "min_spike_ratio": 2.0, "ignore_titles": ["Anasayfa", "Türkiye"]},
}


# ------------------------------------------------------------------ ayrıştırıcılar
@pytest.mark.parametrize("text,expected", [
    ("100+", 100), ("2K+", 2000), ("50K+", 50000), ("1M+", 1_000_000), ("10.000+", 10000), ("", 0), ("?", 0),
])
def test_parse_traffic(text, expected):
    assert parse_traffic(text) == expected


def test_parse_trending_rss_fixture():
    items = parse_trending_rss(fixture_bytes("google_trending_tr.rss"))
    assert len(items) == 10
    by_kw = {i["keyword"]: i for i in items}
    assert by_kw["altın yorum"]["traffic"] == 20000
    assert any("F-35" in t for t in by_kw["savaş uçağı"]["news_titles"])


def test_parse_popular_html_bloomberght():
    html = fixture_bytes("bloomberght_home_popular.html").decode()
    items = parse_popular_html(html, "https://www.bloomberght.com/", 'div.tab-content[data-id="tab-today"] a[href]')
    assert len(items) == 5
    url, title = items[0]
    assert url.startswith("https://www.bloomberght.com/vestel-italya")
    assert title.startswith("Vestel, İtalya")


def test_parse_popular_html_cnbce():
    html = fixture_bytes("cnbce_home_popular.html").decode()
    items = parse_popular_html(html, "https://www.cnbce.com/", ".trend-news a[href]")
    assert len(items) == 5
    assert all(u.startswith("https://www.cnbce.com/") for u, _ in items)
    assert items[0][1].startswith("Made in Europe")


def test_parse_popular_rss():
    items = parse_popular_rss(fixture_bytes("investing_news.rss"))
    assert items and items[0][0].startswith("https://tr.investing.com/")


def test_parse_wiki_top_fixture():
    rows = parse_wiki_top(json.loads(fixture_bytes("wiki_top.json")))
    assert len(rows) == 40
    assert ("G20", 17032, 2) in rows


def test_signal_tokens():
    assert "f35" in signal_tokens("Trump: F-35'ler Türkiye'ye")
    assert "g20" in signal_tokens("Erdoğan'dan G20'de çağrı")
    assert signal_tokens("Altında düşüş", stem=0) == {"altinda", "dusus"}


# ------------------------------------------------------------------ yenileme
class FakeBackend:
    def __init__(self):
        self.calls = []

    def interest(self, keywords, geo, timeframe):
        self.calls.append(list(keywords))
        return {k: [10, 10, 10, 10, 30, 30] for k in keywords}  # son 2 saat 3 kat


@respx.mock
def test_refresher_fills_cache(Session, client):
    respx.get("https://trends.google.com/trending/rss?geo=TR").respond(200, content=fixture_bytes("google_trending_tr.rss"))
    respx.get("https://www.bloomberght.com/").respond(200, content=fixture_bytes("bloomberght_home_popular.html"))
    respx.get(url__regex=r"https://wikimedia\.org/api/rest_v1/metrics/pageviews/top/tr\.wikipedia/all-access/2026/12/15")\
        .respond(200, content=fixture_bytes("wiki_top.json"))
    respx.get(url__regex=r"https://wikimedia\.org/api/.*").respond(404)
    src = SourceConfig(id="bloomberght", name="BHT", type="rss", popular=[
        {"type": "html", "url": "https://www.bloomberght.com/",
         "selector": 'div.tab-content[data-id="tab-today"] a[href]'}])
    backend = FakeBackend()
    st = SignalRefresher(Session, client, [src], cfg=CFG, backend=backend).run(now=NOW)
    assert st.errors == []
    assert st.trending == 10 and st.popular == 5 and st.wiki_days == ["2026-12-15"]
    assert backend.calls == [["altın", "dolar"]]
    with Session() as s:
        assert s.scalar(select(func.count()).select_from(TrendingSearch)) == 10
        assert s.get(TrendInterest, "altın").ratio == pytest.approx(3.0)
        assert s.scalar(select(func.count()).select_from(PopularItem)) == 5
        assert s.scalar(select(func.count()).select_from(WikiTopView)) == 40

    # İkinci tur: ilgi verisi taze olduğu için Trends'e tekrar gidilmez, liste güncellenir
    st2 = SignalRefresher(Session, client, [src], cfg=CFG, backend=backend).run(now=NOW + timedelta(minutes=30))
    assert backend.calls == [["altın", "dolar"]]
    assert st2.trending == 10


@respx.mock
def test_refresher_isolates_failures(Session, client):
    respx.get("https://trends.google.com/trending/rss?geo=TR").respond(500)
    respx.get(url__regex=r"https://wikimedia\.org/.*").respond(404)
    st = SignalRefresher(Session, client, [], cfg=CFG, backend=FakeBackend()).run(now=NOW)
    assert any(e.startswith("trends") for e in st.errors)
    assert st.interest == 2  # Trends RSS hatası ilgi verisini engellemedi


# ------------------------------------------------------------------ eşleştirme
def _event(s, eid, title, members, tickers=()):
    s.add(EventRow(id=eid, title=title, first_seen=NOW - timedelta(hours=2), last_seen=NOW, created_at=NOW,
                   updated_at=NOW, n_articles=len(members), n_sources=len(members), sources=[],
                   tickers=list(tickers)))
    for i, (src, t, url) in enumerate(members):
        s.add(ArticleRow(id=f"{eid}-{i}", source=src, url=url, title=t, fetched_at=NOW, published_at=NOW,
                         event_id=eid, tickers=list(tickers)))


@pytest.fixture
def filled(Session):
    with Session.begin() as s:
        _event(s, 1, "Trump: F-35'ler Türkiye'ye gönderilmeye hazır", [
            ("bloomberght", "Trump: F-35'ler Türkiye'ye gönderilmeye hazır", "https://b.example/f35"),
            ("cnbce", "Trump'tan F-16 ve F-35 mesajı: Türkiye'ye gönderilmeye hazır", "https://c.example/f35"),
        ])
        _event(s, 2, "Erdoğan'dan G20'de finansman çağrısı",
               [("ekonomim", "Erdoğan'dan G20'de finansman çağrısı", "https://e.example/g20")])
        _event(s, 3, "Altın faiz beklentisiyle düşüşte", [
            ("matriks", "Altın faiz beklentisiyle düşüşte", "https://m.example/altin"),
            ("midas", "Altın fiyatları düşüşte", "https://www.bloomberght.com/altin-dusuyor"),
        ])
        _event(s, 4, "Hedef Holding hedef fiyat belirledi", [
            ("matriks", "Kurum THYAO için hedef fiyat belirledi", "https://m.example/hedef")], tickers=["THYAO"])
        _event(s, 5, "Türkiye'de altında yeni dönem",
               [("cnbce", "Türkiye'de vergi düzenlemesi: Altında yeni dönem", "https://c.example/vergi")])
        for i in range(30):  # belge sıklığı için arka plan başlıkları
            s.add(ArticleRow(id=f"bg{i}", source="x", url=f"https://x.example/{i}", title=f"Piyasa notu {i}",
                             fetched_at=NOW))
        s.add(TrendingSearch(id="2026-12-16:f-35 teslimati", keyword="f-35 teslimatı", traffic=2000,
                             news_titles=["Trump şimdi bekliyor... F-35 ve Türkiye'ye gönderilmeye hazır uçaklar"],
                             first_seen=NOW, last_seen=NOW))
        s.add(TrendInterest(keyword="altın", fetched_at=NOW, recent=30, baseline=10, ratio=3.0))
        s.add(TrendInterest(keyword="THYAO", fetched_at=NOW, recent=20, baseline=10, ratio=2.0))
        s.add(PopularItem(id="p1", source="bloomberght", url="https://www.bloomberght.com/altin-dusuyor",
                          title="Altın düşüyor", best_rank=1, list_size=5, first_seen=NOW, last_seen=NOW))
        for day, views in [("2026-12-13", 2000), ("2026-12-14", 2200)]:
            s.add(WikiTopView(day=day, article="G20", views=views, rank=50))
            s.add(WikiTopView(day=day, article="Zz", views=1000, rank=1000))
        for art, views in [("G20", 17032), ("Lockheed_Martin_F-35_Lightning_II", 4000), ("Türkiye", 9000),
                           ("15_Aralık", 5000), ("Özel:Ara", 9000)]:
            s.add(WikiTopView(day="2026-12-15", article=art, views=views, rank=1))
    return Session


def test_compute_signals_matches(filled):
    with filled() as s:
        events = list(s.scalars(select(EventRow).order_by(EventRow.id)))
        sig = compute_signals(s, events, CFG, NOW)

    f35 = sig[1]
    assert f35["google_trends"]["detail"]["arama"] == "f-35 teslimatı"
    assert f35["google_trends"]["detail"]["haber_eslesmesi"] is True
    assert f35["wikipedia"]["detail"]["sayfa"] == "Lockheed_Martin_F-35_Lightning_II"  # F35 kodu ile
    assert f35["wikipedia"]["value"] == pytest.approx(2 / 3, abs=1e-3)  # önceki günlerde yok → taban 1000, 4 kat

    g20 = sig[2]["wikipedia"]
    assert g20["detail"]["sayfa"] == "G20" and g20["detail"]["sicrama"] == pytest.approx(17032 / 2100, rel=1e-3)

    gold = sig[3]
    assert gold["google_trends"]["detail"] == {"tur": "ilgi_sicramasi", "kelime": "altın", "oran": 3.0}
    assert gold["google_trends"]["value"] == 1.0
    assert gold["en_cok_okunan"]["value"] == pytest.approx(0.6)
    assert gold["en_cok_okunan"]["detail"]["listeler"] == ["bloomberght #1"]

    # Hisse kodu ilgisi yalnızca olayın hisseleriyle eşleşir
    assert sig[4]["google_trends"]["detail"]["kelime"] == "THYAO"

    # "altında" ≠ "altın"; "Türkiye" sayfası yok sayılır; eşleşmeyen sinyal 0 olarak gelir
    other = sig[5]
    assert other["google_trends"] == {"value": 0.0, "detail": {}}
    assert other["wikipedia"]["value"] == 0.0
    assert other["en_cok_okunan"]["value"] == 0.0


def _trend(Session, keyword, news, *titles):
    """Tek bir yükselen arama ve olaylar: her olayın Google Trends ayrıntısı."""
    with Session.begin() as s:
        for i, t in enumerate(titles, 1):
            _event(s, i, t, [("x", t, f"https://x.example/e{i}")])
        for i in range(60):
            s.add(ArticleRow(id=f"bg{i}", source="x", url=f"https://x.example/{i}", title=f"Piyasa notu {i}", fetched_at=NOW))
        s.add(TrendingSearch(id=f"k:{keyword}", keyword=keyword, traffic=1000, news_titles=news, first_seen=NOW, last_seen=NOW))
    with Session() as s:
        sig = compute_signals(s, list(s.scalars(select(EventRow).order_by(EventRow.id))), CFG, NOW)
    return [sig[i].get("google_trends", {"detail": {}})["detail"].get("arama") for i in range(1, len(titles) + 1)]


def test_trend_needs_the_searched_word_not_generic_ones(Session):
    # Gerçek yanlışlar: ortak olan yalnızca "satın alıyor" sözüydü
    assert _trend(Session, "isviçre", ["Saat&Saat İsviçreli markayı satın alıyor", "Türk firması satın alıyor"],
                  "Saat&Saat, İsviçreli Maurice Lacroix'yı satın alıyor",
                  "DMR Unlu Mamuller, Alta Gıda'yı satın alıyor",
                  "Tesla Alman robotik şirketini satın alıyor") == ["isviçre", None, None]


def test_trend_ignores_dates_and_question_words(Session):
    # Aramanın ayırt edici sözü yok: hiç hesaba katılmaz
    with Session.begin() as s:
        s.add(TrendingSearch(id="a", keyword="31 aralık yarım gün mü", traffic=200, first_seen=NOW, last_seen=NOW,
                             news_titles=["31 Aralık 2026 yarım gün mü, resmî tatil takvimi"]))
        _event(s, 1, "Dünya borsaları tatil takvimi 31 Aralık 2026", [])
    with Session() as s:
        assert "google_trends" not in compute_signals(s, list(s.scalars(select(EventRow))), CFG, NOW)[1]


def test_trend_partial_common_word_is_not_a_match(Session):
    assert _trend(Session, "yarı yıl tatili ne zaman", ["Yarıyıl tatili ne zaman başlıyor"],
                  "Yarı iletken hisseleri yükseldi", "Ekonomi ve siyaset gündemi 23 Aralık") == [None, None]


def test_interest_keyword_accepts_short_suffix(Session):
    with Session.begin() as s:
        for i, t in enumerate(["Benzine dev zam", "Gümüşhane'de kar", "Asgari ücrette son durum", "Benzin istasyonu"], 1):
            _event(s, i, t, [("x", t, f"https://x.example/e{i}")])
        for kw in ("benzin", "gümüş", "asgari ücret"):
            s.add(TrendInterest(keyword=kw, fetched_at=NOW, recent=30, baseline=10, ratio=3.0))
    with Session() as s:
        sig = compute_signals(s, list(s.scalars(select(EventRow).order_by(EventRow.id))), CFG, NOW)
    assert [sig[i]["google_trends"]["detail"].get("kelime") for i in range(1, 5)] == ["benzin", None, "asgari ücret", "benzin"]


def test_interest_ratio_compares_same_hours():
    day = [0] * 8 + [40] * 16                       # gece kimse aramıyor, gündüz 40
    week = day * 7
    assert interest_ratio(week + day[:10], 2)[2] == pytest.approx(1.0)      # sabah 9-10: olağan
    assert interest_ratio(week + day[:8] + [80, 80], 2)[2] == pytest.approx(2.0)
    assert interest_ratio([0] * 100 + [0, 1], 2)[2] == pytest.approx(0.5)   # tek arama sıçrama değil
    assert interest_ratio([10, 10, 30, 30], 2) == (30, 10, 3.0)             # kısa seri
    assert interest_ratio([], 2)[2] is None


def test_compute_signals_without_data(Session):
    with Session.begin() as s:
        _event(s, 1, "Bir olay", [("a", "Bir olay", "https://a.example/1")])
    with Session() as s:
        sig = compute_signals(s, list(s.scalars(select(EventRow))), CFG, NOW)
    assert sig == {1: {}}  # veri yoksa sinyal eksik sayılır, ağırlığı diğerlerine dağılır


def test_score_event_accepts_signal_dicts():
    facts = EventFacts(n_sources=2, n_articles=2, first_seen=NOW, last_seen=NOW, tickers=[],
                       extra={"google_trends": {"value": 0.5, "detail": {"arama": "x"}}})
    cfg = {"weights": {"kaynak_sayisi": 0.5, "google_trends": 0.5, "wikipedia": 0.2}}
    score, br = score_event(facts, cfg, NOW)
    assert set(br) == {"kaynak_sayisi", "google_trends"}
    assert br["google_trends"]["ham"] == {"arama": "x"}
    assert br["google_trends"]["katki"] == pytest.approx(25.0)
