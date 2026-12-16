"""Aşama 6: çerezsiz tıklama sayımı, paylaşım metinleri, Telegram/e-posta gönderimi."""
from datetime import timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.captions import IG_LIMIT, X_LIMIT, X_URL_LEN, captions
from app.clicks import ClickCounter, event_clicks, move_clicks, prune
from app.db import ClickCount, EventRow, Report
from app.notify import send_all, send_email, send_telegram, telegram_messages
from app.signals.compute import compute_signals
from app.timeutil import utcnow
from app.web import create_app

NOW = utcnow()
UA = "Mozilla/5.0 (X11; Linux x86_64) Firefox/140.0"


def _ev(s, eid, title="Olay"):
    s.add(EventRow(id=eid, title=title, first_seen=NOW - timedelta(hours=2), last_seen=NOW, created_at=NOW,
                   updated_at=NOW, n_articles=1, n_sources=1, sources=["a"], tickers=[], score=50.0))


def _report(n_items=3, long=False):
    words = "çok uzun bir açıklama metni " * (40 if long else 1)
    items = []
    for i in range(1, n_items + 1):
        items.append({"rank": i, "event_ids": [100 + i], "title": f"Başlık {i} <b>& ok</b>",
                      "summary": f"Özet {i}. {words}", "why": f"Neden {i}. {words}", "tickers": ["THYAO", "ASELS"],
                      "score": 60.0, "n_sources": 1, "score_breakdown": {}, "llm": False,
                      "sources": [{"source": "cnbce", "source_name": "CNBC-e",
                                   "url": f"https://www.cnbce.com/h-{i}?a=1&b=2", "title": "x",
                                   "published_at": "2026-12-15T18:07+03:00"}]})
    return {"date": "2026-12-16", "window": {"start": "2026-12-15T08:00+03:00", "end": "2026-12-16T08:00+03:00"},
            "created_at": "2026-12-16T08:01:00+03:00", "summary": "Günün özeti " + words, "items": items,
            "generator": {"llm": False, "model": None, "usage": None, "error": None}}


# ------------------------------------------------------------------ tıklama sayımı
def test_click_counter_dedupes_and_respects_privacy(Session):
    with Session.begin() as s:
        _ev(s, 1)
    cc = ClickCounter(Session)
    assert cc.record(1, "out", ip="10.0.0.1", user_agent=UA, now=NOW)
    assert not cc.record(1, "out", ip="10.0.0.1", user_agent=UA, now=NOW)  # aynı kişi, aynı gün
    assert cc.record(1, "view", ip="10.0.0.1", user_agent=UA, now=NOW)  # farklı tür sayılır
    assert cc.record(1, "out", ip="10.0.0.2", user_agent=UA, now=NOW)
    assert not cc.record(1, "out", ip="10.0.0.3", user_agent=UA, dnt=True, now=NOW)
    assert not cc.record(1, "out", ip="10.0.0.4", user_agent="Googlebot/2.1", now=NOW)
    assert not cc.record(1, "out", ip="10.0.0.5", user_agent="", now=NOW)
    assert not cc.record(1, "paylas", ip="10.0.0.6", user_agent=UA, now=NOW)
    assert not cc.record(99, "out", ip="10.0.0.7", user_agent=UA, now=NOW)  # bilinmeyen olay
    # ertesi gün tuz değişir, aynı kişi yeniden sayılır
    assert cc.record(1, "out", ip="10.0.0.1", user_agent=UA, now=NOW + timedelta(days=1))
    with Session() as s:
        rows = list(s.scalars(select(ClickCount)))
        assert sum(r.count for r in rows) == 4
        assert {c.name for c in ClickCount.__table__.columns} == {"event_id", "hour", "kind", "count"}  # IP yok
        assert event_clicks(s, NOW - timedelta(hours=1)) == {1: 4}


def test_move_and_prune_clicks(Session):
    with Session.begin() as s:
        _ev(s, 1)
        _ev(s, 2)
    cc = ClickCounter(Session)
    cc.record(1, "out", ip="a", user_agent=UA, now=NOW)
    cc.record(2, "out", ip="b", user_agent=UA, now=NOW)
    cc.record(2, "out", ip="c", user_agent=UA, now=NOW - timedelta(days=100))
    with Session.begin() as s:
        move_clicks(s, 1, 2)
    with Session.begin() as s:
        assert event_clicks(s, NOW - timedelta(days=200)) == {2: 3}
        prune(s, days=90)
    with Session() as s:
        assert event_clicks(s, NOW - timedelta(days=200)) == {2: 2}


def test_site_clicks_signal_needs_enough_traffic(Session):
    with Session.begin() as s:
        _ev(s, 1)
        _ev(s, 2)
        s.add(ClickCount(event_id=1, hour=NOW.replace(minute=0, second=0, microsecond=0), kind="out", count=8))
    cfg = {"site_tiklanma": {"lookback_hours": 24, "min_total": 20, "cap": 50}}
    with Session() as s:
        evs = list(s.scalars(select(EventRow)))
        assert all("site_tiklanma" not in v for v in compute_signals(s, evs, cfg, NOW).values())
    with Session.begin() as s:
        s.add(ClickCount(event_id=1, hour=NOW.replace(minute=0, second=0, microsecond=0), kind="view", count=42))
    with Session() as s:
        sig = compute_signals(s, list(s.scalars(select(EventRow))), cfg, NOW)
    assert sig[1]["site_tiklanma"] == {"value": 1.0, "detail": {"tiklama": 50}}
    assert sig[2]["site_tiklanma"] == {"value": 0.0, "detail": {}}


@pytest.fixture
def web(Session):
    with Session.begin() as s:
        _ev(s, 7)
        s.add(Report(date="2026-12-16", created_at=NOW, model=None, llm=False, data=_report()))
    return TestClient(create_app(Session))


def test_beacon_endpoint(web, Session):
    h = {"user-agent": UA, "content-type": "text/plain"}
    r = web.post("/t", content='{"e": 7, "k": "out"}', headers=h)
    assert r.status_code == 204 and "set-cookie" not in r.headers
    assert web.post("/t", content='{"e": 7, "k": "out"}', headers={**h, "dnt": "1"}).status_code == 204
    assert web.post("/t", content="bozuk", headers=h).status_code == 204
    assert web.post("/t", content='{"e": 7, "k": "view"}', headers={**h, "sec-gpc": "1"}).status_code == 204
    with Session() as s:
        assert event_clicks(s, NOW - timedelta(hours=2)) == {7: 1}


def test_event_page_has_beacon_hooks(web):
    html = web.get("/olay/7").text
    assert 'data-view="7"' in html


# ------------------------------------------------------------------ paylaşım metinleri
def _x_len(text: str) -> int:
    n = len(text)
    for w in text.split():
        if w.startswith("http"):
            n += X_URL_LEN - len(w)
    return n


@pytest.mark.parametrize("long", [False, True])
def test_captions_fit_limits(long):
    c = captions(_report(n_items=12, long=long), "https://radar.example", {"hashtags": ["#borsa"], "x_max_items": 5})
    assert len(c["x_dizi"]) == 6 and len(c["x_tekil"]) == 12
    for post in c["x_dizi"] + [x["metin"] for x in c["x_tekil"]]:
        assert _x_len(post) <= X_LIMIT
    assert c["x_dizi"][0].endswith("https://radar.example/rapor/2026-12-16")
    assert c["x_dizi"][1].startswith("1) Başlık 1") and c["x_dizi"][1].endswith("/olay/101")
    assert "#THYAO" in c["x_tekil"][0]["metin"]
    assert len(c["instagram"]) <= IG_LIMIT and "#borsa" in captions(_report(), "", {"hashtags": ["#borsa"]})["instagram"]


def test_caption_routes(web):
    j = web.get("/api/paylasim/2026-12-16").json()
    assert j["tarih"] == "2026-12-16" and j["x_dizi"]
    assert web.get("/api/paylasim/2026-01-01").status_code == 404
    html = web.get("/paylasim/2026-12-16").text
    assert "X dizisi" in html and "Instagram" in html and "data-copy" in html
    assert 'href="/paylasim/2026-12-16"' in web.get("/rapor/2026-12-16").text


# ------------------------------------------------------------------ Telegram / e-posta
def test_telegram_messages_escape_and_split():
    msgs = telegram_messages(_report(n_items=15, long=True), "https://radar.example", max_items=15)
    assert len(msgs) > 1 and all(len(m) <= 4096 for m in msgs)
    joined = "\n".join(msgs)
    assert "Başlık 1 &lt;b&gt;&amp; ok&lt;/b&gt;" in joined
    assert 'href="https://www.cnbce.com/h-1?a=1&amp;b=2"' in joined
    assert msgs[-1].endswith('<a href="https://radar.example/rapor/2026-12-16">Raporun tamamı</a>')


@respx.mock
def test_send_telegram(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:GIZLI")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "@kanal")
    route = respx.post("https://api.telegram.org/bot123:GIZLI/sendMessage").mock(
        return_value=httpx.Response(200, json={"ok": True}))
    with httpx.Client() as c:
        assert send_telegram(_report(), {"site_url": "https://r.example"}, client=c) == 1
    body = route.calls[0].request.content.decode()
    assert '"chat_id":"@kanal"' in body.replace(" ", "") and '"parse_mode":"HTML"' in body.replace(" ", "")

    route.mock(side_effect=httpx.ConnectError("bağlanılamadı https://api.telegram.org/bot123:GIZLI/sendMessage"))
    with httpx.Client() as c, pytest.raises(RuntimeError) as err:
        send_telegram(_report(), {}, client=c)
    assert "GIZLI" not in str(err.value) and err.value.__cause__ is None


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.calls = host, port, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, pw):
        self.calls.append(("login", user))

    def send_message(self, msg, to_addrs):
        FakeSMTP.sent.append((self, msg, to_addrs))


def test_send_email(monkeypatch):
    for k, v in {"SMTP_HOST": "smtp.example", "SMTP_PORT": "2525", "SMTP_USER": "u@example.com",
                 "SMTP_PASSWORD": "pw", "SMTP_TO": "a@example.com, b@example.com"}.items():
        monkeypatch.setenv(k, v)
    FakeSMTP.sent = []
    send_email(_report(), {"site_url": "https://r.example", "email": {"subject": "Radar — {tarih}"}},
               smtp_factory=FakeSMTP)
    smtp, msg, to = FakeSMTP.sent[0]
    assert (smtp.host, smtp.port) == ("smtp.example", 2525)
    assert smtp.calls == ["starttls", ("login", "u@example.com")]
    assert to == ["a@example.com", "b@example.com"]
    assert msg["Subject"] == "Radar — 16 Aralık 2026 Çarşamba"
    html = msg.get_body(("html",)).get_content()
    plain = msg.get_body(("plain",)).get_content()
    assert "&lt;b&gt;" in html and "https://www.cnbce.com/h-1?a=1&amp;b=2" in html
    assert "https://www.cnbce.com/h-1?a=1&b=2" in plain and "https://r.example/rapor/2026-12-16" in plain


def test_send_all_isolates_channels(monkeypatch):
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SMTP_HOST", "SMTP_TO"):
        monkeypatch.delenv(k, raising=False)
    assert send_all(_report(), {"telegram": {"enabled": False}, "email": {"enabled": False}}) == {}
    out = send_all(_report(), {"telegram": {"enabled": True}, "email": {"enabled": False}})
    assert out["telegram"].startswith("hata:") and "email" not in out
    out = send_all(_report(), {"telegram": {}, "email": {}}, force=True)
    assert out == {"telegram": "atlandı (.env'de ayarı yok)", "email": "atlandı (.env'de ayarı yok)"}

    monkeypatch.setattr("app.notify.send_telegram", lambda r, c: (_ for _ in ()).throw(RuntimeError("çöktü")))
    monkeypatch.setattr("app.notify.send_email", lambda r, c: None)
    out = send_all(_report(), {"telegram": {"enabled": True}, "email": {"enabled": True}})
    assert out == {"telegram": "hata: çöktü", "email": "gönderildi"}


def test_beacon_survives_locked_database(web, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def locked(*a, **k):
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    monkeypatch.setattr(ClickCounter, "record", locked)
    r = web.post("/t", content='{"e": 7, "k": "out"}', headers={"user-agent": UA})
    assert r.status_code == 204
