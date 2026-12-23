"""Sayfanın okuduğu belgeler: radar/live, radar/index, radar/status, events/b<n>, reports/<gün>.

Olaylar 100'lük kümeler hâlinde yazılır (olay 512 → events/b5). Küme, son 48 saatten eski olaylarını
da taşıdığı için eldeki sürümünün üstüne eklenir; veritabanında artık olmayan yeni bir olay, haberinin
geçtiği olaya yönlendirilir ({"m": yeni kimlik}).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ..connectors import SourceConfig
from ..db import ArticleRow, EventRow, Report, SourceStatus
from ..normalize import truncate
from ..report.builder import live_items
from ..repository import sort_time
from ..settings import get_settings
from ..tickers import TickerExtractor
from ..timeutil import to_ist

SHARD = 100
MAX_ARTICLES = 20            # olay sayfasında listelenen haber (KAP yığınları için sınır)
TICKER_DAYS = 30
TICKER_EVENTS = 20
KEEP_DAYS = 45
DOC_LIMIT = 240_000          # belge sınırı 256 KiB


def size(doc: dict) -> int:
    return len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode())


def iso(dt: datetime | None) -> str | None:
    return to_ist(dt).isoformat(timespec="minutes") if dt else None


def shard_id(event_id: int) -> str:
    return f"b{event_id // SHARD}"


def _breakdown(b: dict | None) -> dict:
    return {k: {"ham": v.get("ham"), "deger": round(v.get("deger", 0), 3), "katki": round(v.get("katki", 0), 1)}
            for k, v in (b or {}).items()}


def _event(ev: EventRow, arts: list[ArticleRow], names: dict[str, str]) -> dict:
    return {
        "id": ev.id, "title": ev.title, "score": round(ev.score, 1), "breakdown": _breakdown(ev.score_breakdown),
        "first_seen": iso(ev.first_seen), "last_seen": iso(ev.last_seen), "n_sources": ev.n_sources,
        "n_articles": ev.n_articles, "tickers": ev.tickers or [],
        "articles": [{"source": a.source, "source_name": names.get(a.source, a.source), "title": a.title,
                      "summary": truncate(a.summary or "", 200), "url": a.url,
                      "published_at": iso(a.published_at or a.fetched_at)} for a in arts[-MAX_ARTICLES:]],
    }


def event_shards(s: Session, old: dict[str, dict], names: dict[str, str], now: datetime,
                 hours: float = 48) -> dict[str, dict]:
    since = (now - timedelta(hours=hours)).replace(tzinfo=None)
    events = list(s.scalars(select(EventRow).where(EventRow.last_seen >= since)))
    arts: dict[int, list[ArticleRow]] = {}
    for a in s.scalars(select(ArticleRow).where(ArticleRow.event_id.is_not(None), ArticleRow.is_noise.is_(False))
                       .order_by(sort_time())):
        arts.setdefault(a.event_id, []).append(a)
    shards = {k: {"events": dict(v.get("events", {}))} for k, v in old.items()}
    for ev in events:
        shards.setdefault(shard_id(ev.id), {"events": {}})["events"][str(ev.id)] = _event(ev, arts.get(ev.id, []), names)

    alive = {ev.id for ev in events}
    by_url = {a.url: a.event_id for rows in arts.values() for a in rows}
    cut = to_ist(now - timedelta(hours=hours)).isoformat()
    for doc in shards.values():
        for key, ev in doc["events"].items():
            if "m" in ev or int(key) in alive or (ev.get("last_seen") or "") < cut:
                continue
            target = next((by_url[a["url"]] for a in ev.get("articles", []) if by_url.get(a["url"]) in alive), None)
            if target:
                doc["events"][key] = {"m": target}
        doc["last"] = max((e.get("last_seen") or "" for e in doc["events"].values()), default="")
        if size(doc) > DOC_LIMIT:
            for ev in doc["events"].values():
                for a in ev.get("articles", []):
                    a["summary"] = ""
    return shards


def index_doc(s: Session, old: dict, shards: dict[str, dict], reports: list[dict], now: datetime,
              hours: float = 48) -> dict:
    """Arşiv günleri, hisse sayfaları ve olay kümelerinin listesi. Eski satırlar önceki belgeden taşınır."""
    since = (now - timedelta(hours=hours)).replace(tzinfo=None)
    oldest = to_ist(now - timedelta(days=TICKER_DAYS)).isoformat()
    alive_cut = to_ist(now - timedelta(hours=hours)).isoformat()
    tickers: dict[str, dict] = {}
    for code, t in (old.get("tickers") or {}).items():
        # son 48 saatin satırları veritabanından yeniden yazılır (birleşen olaylar düşsün)
        tickers[code] = {"events": [e for e in t.get("events", []) if oldest <= e["last_seen"] < alive_cut],
                         "reports": [r for r in t.get("reports", []) if r["date"] >= oldest[:10]]}
    for ev in s.scalars(select(EventRow).where(EventRow.last_seen >= since)):
        for code in ev.tickers or []:
            t = tickers.setdefault(code, {"events": [], "reports": []})
            t["events"] = [e for e in t["events"] if e["id"] != ev.id]
            t["events"].append({"id": ev.id, "title": ev.title, "score": round(ev.score, 1),
                                "n_sources": ev.n_sources, "last_seen": iso(ev.last_seen)})
    days = {r["date"]: r for r in old.get("reports", [])}
    for rep in reports:
        days[rep["date"]] = {"date": rep["date"], "llm": bool(rep["generator"]["llm"]), "count": len(rep["items"])}
        for t in tickers.values():
            t["reports"] = [r for r in t["reports"] if r["date"] != rep["date"]]
        for it in rep["items"]:
            for code in it["tickers"]:
                tickers.setdefault(code, {"events": [], "reports": []})["reports"].append(
                    {"date": rep["date"], "rank": it["rank"], "title": it["title"], "why": it["why"]})
    known = TickerExtractor.from_csv(get_settings().config_dir / "bist_companies.csv").companies
    limit = TICKER_EVENTS
    while True:
        out = {code: {"name": known[code].name if code in known else "",
                      "events": sorted(t["events"], key=lambda e: e["last_seen"], reverse=True)[:limit],
                      "reports": sorted(t["reports"], key=lambda r: (r["date"], -r["rank"]), reverse=True)[:limit]}
               for code, t in sorted(tickers.items()) if t["events"] or t["reports"]}
        doc = {"reports": sorted(days.values(), key=lambda r: r["date"], reverse=True), "tickers": out,
               "shards": {**(old.get("shards") or {}), **{k: v["last"] for k, v in shards.items()}}}
        if size(doc) <= DOC_LIMIT or limit <= 1:
            return doc
        limit //= 2


def status_doc(s: Session, sources: list[SourceConfig], now: datetime) -> dict:
    st = {r.source_id: r for r in s.scalars(select(SourceStatus))}
    since = (now - timedelta(hours=24)).replace(tzinfo=None)
    last24 = dict(s.execute(select(ArticleRow.source, func.count()).where(ArticleRow.fetched_at >= since)
                            .group_by(ArticleRow.source)).all())
    rows = []
    for c in sources:
        r = st.get(c.id)
        state = "kapalı" if not c.enabled else "bekliyor" if r is None else "hata" if r.consecutive_failures else "çalışıyor"
        rows.append({"id": c.id, "name": c.name, "state": state,
                     "last_success": iso(r.last_success_at) if r else None, "last_new": r.last_new if r else None,
                     "last24": last24.get(c.id, 0),
                     "error": truncate(r.last_error or "", 200) if r and r.consecutive_failures else None})
    return {"updatedAt": iso(now), "sources": rows}


def live_doc(Session_: sessionmaker[Session], now: datetime) -> dict:
    return {"updatedAt": iso(now), "events": live_items(Session_, now=now)}


def field_doc(s: Session, now: datetime, limit: int = 1200) -> dict:
    """Açılış sahnesi: dünden bugüne bütün olaylar. Sütunlar hâlinde (iç içe dizi yok), puana göre sıralı.
    `at`: son haberin İstanbul saatiyle günün kaçıncı dakikası olduğu."""
    start = to_ist(now).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    rows = list(s.scalars(select(EventRow).where(EventRow.last_seen >= start.astimezone(timezone.utc).replace(tzinfo=None))
                          .order_by(EventRow.score.desc())))
    top = rows[:limit]
    local = [to_ist(e.last_seen) for e in top]
    return {"updatedAt": iso(now), "total": len(rows), "id": [e.id for e in top],
            "score": [round(e.score) for e in top], "at": [d.hour * 60 + d.minute for d in local],
            "title": [truncate(e.title, 90) for e in top]}


def report_doc(report: dict) -> dict:
    items = [{**{k: v for k, v in it.items() if k != "llm"}, "score_breakdown": _breakdown(it["score_breakdown"])}
             for it in report["items"]]
    return {**report, "generator": {"llm": report["generator"]["llm"]}, "items": items}


def saved_report(s: Session, day: str) -> dict | None:
    r = s.get(Report, day)
    return r.data if r else None
