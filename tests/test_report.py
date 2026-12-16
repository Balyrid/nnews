"""Aşama 4: günlük rapor (Claude çağrısı sahte istemciyle)."""
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.db import ArticleRow, EventRow
from app.report import llm
from app.report.__main__ import main as report_main
from app.report.builder import build_report, live_items, load_report, parse_date, report_window, save_report

NOW = datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc)  # 12:30 İstanbul
DAY = date(2026, 12, 16)
CFG = {"schedule": "08:00", "window_hours": 24, "min_events": 2, "max_events": 5, "min_score": 0,
       "articles_per_event": 6, "claude": {"model": "claude-opus-5-5", "effort": "medium", "fallbacks": "default"}}
SCFG = {"weights": {"kaynak_sayisi": 0.5, "tazelik": 0.5}, "params": {}}


class FakeClient:
    def __init__(self, payload=None, stop_reason="end_turn"):
        self.payload, self.stop_reason, self.calls = payload, stop_reason, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        text = json.dumps(self.payload, ensure_ascii=False) if self.payload is not None else ""
        return SimpleNamespace(stop_reason=self.stop_reason, stop_details=None, model=kw["model"],
                               content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=1200, output_tokens=800))


@pytest.fixture
def db(Session):
    """Rapor saatinden (08:00 İst = 05:00 UTC) önce 3 olay, sonra 1 olay."""
    t0 = datetime(2026, 12, 16, 4, 0, tzinfo=timezone.utc)
    events = [
        (1, "Fed/Williams: 2027'de ilave sıkılaşma gerekebilir", ["bloomberght", "cnbce", "matriks"], []),
        (2, "Vestel İtalya'daki bağlı ortaklığını tasfiye ediyor", ["bloomberght", "matriks"], ["VESTL"]),
        (3, "Trump: F-35'ler Türkiye'ye gönderilmeye hazır", ["cnbce"], []),
        (4, "Rapor saatinden sonraki olay", ["cnbce", "bloomberght"], []),
    ]
    with Session.begin() as s:
        for eid, title, srcs, tickers in events:
            t = t0 + timedelta(hours=3) if eid == 4 else t0 - timedelta(hours=eid)
            s.add(EventRow(id=eid, title=title, first_seen=t, last_seen=t, created_at=t, updated_at=t,
                           n_articles=len(srcs), n_sources=len(srcs), sources=srcs, tickers=tickers, score=50.0 - eid))
            for i, src in enumerate(srcs):
                s.add(ArticleRow(id=f"{eid}{i}", source=src, url=f"https://{src}.example/{eid}", title=f"{title} ({src})",
                                 summary="Kısa giriş." if i == 0 else "", published_at=t, fetched_at=t, event_id=eid,
                                 tickers=tickers))
        s.add(ArticleRow(id="1x", source="cnbce", url="https://cnbce.example/1x", title="tekrar", published_at=t0,
                         fetched_at=t0, event_id=1, duplicate_of="11"))
    return Session


def test_parse_date():
    assert parse_date("bugün", NOW) == DAY
    assert parse_date("dün", NOW) == date(2026, 12, 15)
    assert parse_date("2026-12-01") == date(2026, 12, 1)
    assert parse_date("01.12.2026") == date(2026, 12, 1)
    with pytest.raises(ValueError):
        parse_date("yarın")


def test_report_window_ends_at_schedule_or_now():
    start, end = report_window(DAY, CFG, NOW)
    assert end.isoformat() == "2026-12-16T08:00:00+03:00" and end - start == timedelta(hours=24)
    early = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)  # 06:00 İstanbul: rapor saatinden önce
    assert report_window(DAY, CFG, early)[1] == early


def test_report_with_claude(db):
    payload = {
        "gunun_ozeti": "Fed'den sıkılaşma mesajı ve şirket haberleri öne çıktı.",
        "olaylar": [
            {"olay_idleri": [1], "baslik": "Fed'den 2027 için ek sıkılaşma sinyali",
             "ozet": "Williams ek faiz artışı gerekebileceğini söyledi.", "neden_onemli": "Kur ve faiz beklentilerini etkiler.",
             "hisseler": ["THYAO"]},  # olayda olmayan kod: atılmalı
            {"olay_idleri": [2, 3, 99], "baslik": "Vestel İtalya'dan çekiliyor", "ozet": "Tasfiye kararı.",
             "neden_onemli": "Avrupa stratejisi değişiyor.", "hisseler": ["vestl"]},
        ],
    }
    client = FakeClient(payload)
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, client=client, now=NOW)

    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    prompt = call["messages"][0]["content"]
    assert "Olay 1 — " in prompt and "Kısa giriş." in prompt
    assert "Rapor saatinden sonraki olay" not in prompt
    assert "tekrar" not in prompt  # aynı kaynağın tekrar haberi gönderilmez

    assert r["generator"]["llm"] is True and r["generator"]["usage"]["output_tokens"] == 800
    assert r["summary"].startswith("Fed'den")
    assert [it["event_ids"] for it in r["items"]] == [[1], [2, 3]]
    first, second = r["items"]
    assert first["title"] == "Fed'den 2027 için ek sıkılaşma sinyali" and first["tickers"] == []
    assert first["why"] == "Kur ve faiz beklentilerini etkiler."
    assert {s["url"] for s in first["sources"]} == {f"https://{x}.example/1" for x in ("bloomberght", "cnbce", "matriks")}
    assert second["tickers"] == ["VESTL"]
    assert len(second["sources"]) == 3 and second["n_sources"] == 3  # birleştirilen olayların tüm linkleri
    assert all(it["sources"] for it in r["items"])


def test_report_adds_events_model_skipped(db):
    client = FakeClient({"gunun_ozeti": "x", "olaylar": [{"olay_idleri": [2], "baslik": "b", "ozet": "o",
                                                          "neden_onemli": "n", "hisseler": []}]})
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, client=client, now=NOW)
    assert [it["event_ids"] for it in r["items"]] == [[2], [1], [3]]
    assert [it["llm"] for it in r["items"]] == [True, False, False]


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_report_falls_back_without_llm_text(db, stop_reason):
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, client=FakeClient({}, stop_reason=stop_reason), now=NOW)
    assert r["generator"]["llm"] is False and r["generator"]["error"]
    assert [it["event_ids"] for it in r["items"]] == [[1], [2], [3]]
    assert r["items"][0]["summary"] == "Kısa giriş."


def test_report_without_key(db, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, now=NOW)
    assert r["generator"]["error"] == "ANTHROPIC_API_KEY tanımlı değil"
    assert len(r["items"]) == 3


def test_fallbacks_off_uses_plain_endpoint(db):
    client = FakeClient({"gunun_ozeti": "", "olaylar": []})
    cfg = {**CFG, "claude": {**CFG["claude"], "fallbacks": "off"}}
    build_report(db, DAY, cfg=cfg, scfg=SCFG, client=client, now=NOW)
    assert "fallbacks" not in client.calls[0] and "betas" not in client.calls[0]


def test_save_and_load(db, tmp_path):
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, use_llm=False, now=NOW)
    path = save_report(db, r, tmp_path)
    assert json.loads(path.read_text(encoding="utf-8"))["date"] == "2026-12-16"
    assert load_report(db, DAY)["items"][0]["event_ids"] == [1]
    save_report(db, r, None)  # tekrar kayıt üzerine yazar


def test_no_full_text_in_report(db):
    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, use_llm=False, now=NOW)
    for it in r["items"]:
        assert len(it["summary"]) <= 300
        assert set(it["sources"][0]) == {"source", "source_name", "title", "url", "published_at"}


def test_live_items(db):
    items = live_items(db, {"live": {"hours": 8, "limit": 2}}, now=NOW)
    assert [i["id"] for i in items] == [1, 2]


def test_cli_dry_run(db, monkeypatch, capsys):
    monkeypatch.setattr("app.report.__main__.init_db", lambda: db)
    monkeypatch.setattr("app.report.__main__.build_report",
                        lambda S, day, cfg, use_llm: build_report(S, DAY, cfg=CFG, scfg=SCFG, use_llm=False, now=NOW))
    assert report_main(["--date", "bugün", "--dry-run", "--no-llm"]) == 0
    out = capsys.readouterr().out
    assert "GÜNLÜK RAPOR — 2026-12-16" in out and "https://bloomberght.example/1" in out


def test_render_input_is_compact():
    text = llm.render_input("16.12.2026", [{"id": 7, "score": 61.2, "n_sources": 2, "tickers": ["ASELS"], "signals": "",
                                            "articles": [{"source_name": "BHT", "time": "16.12 09:00",
                                                          "title": "Başlık", "lead": ""}]}])
    assert "## Olay 7 — puan 61, 2 kaynak, hisseler: ASELS" in text and "- [BHT, 16.12 09:00] Başlık" in text


@pytest.mark.parametrize("exc", ["validation", "unexpected"])
def test_unexpected_llm_errors_fall_back_to_plain_report(db, exc):
    import anthropic
    import httpx

    class Broken(FakeClient):
        def _create(self, **kw):
            if exc == "validation":
                resp = httpx.Response(200, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
                raise anthropic.APIResponseValidationError(response=resp, body=None)
            raise ValueError("beklenmeyen")

    r = build_report(db, DAY, cfg=CFG, scfg=SCFG, client=Broken(), now=NOW)
    assert r["items"] and not r["generator"]["llm"] and r["generator"]["error"]
