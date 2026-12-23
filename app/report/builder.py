"""Günlük rapor: olay seçimi, Claude girdisi, çıktının doğrulanması ve saklanması.

Kaynak linkleri modelden değil veritabanından gelir; böylece her maddede olaya ait tüm linkler
eksiksiz ve doğru yer alır.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..db import ArticleRow, EventRow, Report
from ..normalize import truncate
from ..scoring import EventFacts, load_scoring_config, score_event
from ..settings import ROOT, get_settings
from ..sources import load_sources
from ..timeutil import IST, to_ist, utcnow
from . import llm

log = logging.getLogger(__name__)
_TICKER = re.compile(r"^[A-Z][A-Z0-9]{2,5}$")


def load_report_config(path: Path | None = None) -> dict:
    path = path or get_settings().config_dir / "report.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def parse_date(text: str, now: datetime | None = None) -> date:
    """'bugün' / 'dün' / 'YYYY-MM-DD' / 'GG.AA.YYYY' → İstanbul takvim günü."""
    today = to_ist(now or utcnow()).date()
    t = text.strip().lower()
    if t in ("bugün", "bugun", "today"):
        return today
    if t in ("dün", "dun", "yesterday"):
        return today - timedelta(days=1)
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Tarih anlaşılamadı: {text!r} (bugün, dün, YYYY-MM-DD)")


def report_window(day: date, cfg: dict, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Rapor saatinde biten pencere. Bugünün raporu saatinden önce üretilirse pencere şimdi biter."""
    hh, mm = (int(x) for x in str(cfg.get("schedule", "08:00")).split(":"))
    end = datetime.combine(day, time(hh, mm), tzinfo=IST)
    now = now or utcnow()
    end = min(end, now.astimezone(IST))
    return end - timedelta(hours=float(cfg.get("window_hours", 24))), end


def select_events(s: Session, start: datetime, end: datetime, cfg: dict, scfg: dict) -> list[tuple[EventRow, float, dict]]:
    """Penceredeki olayları rapor anına göre yeniden puanlar ve en önemlilerini seçer."""
    q = select(EventRow).where(EventRow.last_seen >= start, EventRow.first_seen <= end)
    ranked = []
    for ev in s.scalars(q):
        facts = EventFacts(n_sources=ev.n_sources, n_articles=ev.n_articles, first_seen=ev.first_seen,
                           last_seen=min(ev.last_seen, end), tickers=ev.tickers or [], extra=ev.signals)
        score, breakdown = score_event(facts, scfg, end)
        ranked.append((ev, score, breakdown))
    ranked.sort(key=lambda x: (-x[1], -x[0].n_sources))
    lo, hi = int(cfg.get("min_events", 10)), int(cfg.get("max_events", 15))
    min_score = float(cfg.get("min_score", 0))
    return [r for i, r in enumerate(ranked[:hi]) if i < lo or r[1] >= min_score]


def _articles(s: Session, ev: EventRow, end: datetime) -> list[ArticleRow]:
    rows = s.scalars(select(ArticleRow).where(ArticleRow.event_id == ev.id, ArticleRow.is_noise.is_(False),
                                              ArticleRow.duplicate_of.is_(None)))
    arts = [a for a in rows if (a.published_at or a.fetched_at) <= end + timedelta(minutes=5)]
    return sorted(arts, key=lambda a: a.published_at or a.fetched_at)


def _signal_text(signals: dict | None) -> str:
    parts = []
    for name, sig in (signals or {}).items():
        d, v = sig.get("detail") or {}, sig.get("value", 0)
        if not v:
            continue
        if name == "google_trends":
            parts.append(f"Google'da '{d.get('arama') or d.get('kelime')}' araması yükseliyor")
        elif name == "en_cok_okunan":
            parts.append(f"en çok okunanlarda ({', '.join(d.get('listeler', []))})")
        elif name == "wikipedia":
            parts.append(f"Vikipedi'de '{d.get('sayfa', '').replace('_', ' ')}' sayfası ilgi görüyor")
    return "; ".join(parts)


def _source_names() -> dict[str, str]:
    try:
        return {c.id: c.name for c in load_sources()[1]}
    except Exception:  # noqa: BLE001 - görünen ad yalnızca süs
        return {}


def build_report(Session: sessionmaker[Session], day: date, *, cfg: dict | None = None, scfg: dict | None = None,
                 use_llm: bool = True, client=None, now: datetime | None = None, generate=None) -> dict:
    """`generate(metin, ayar) -> LLMResult` verilirse Claude API yerine o kullanılır (artifact sürümü)."""
    cfg = cfg if cfg is not None else load_report_config()
    scfg = scfg if scfg is not None else load_scoring_config()
    start, end = report_window(day, cfg, now)
    names = _source_names()
    per_event = int(cfg.get("articles_per_event", 6))

    with Session() as s:
        selected = select_events(s, start, end, cfg, scfg)
        inputs, by_id = [], {}
        for ev, score, breakdown in selected:
            arts = _articles(s, ev, end)
            if not arts:
                continue
            sources = [{
                "source": a.source, "source_name": names.get(a.source, a.source), "title": a.title,
                "url": a.url, "published_at": to_ist(a.published_at or a.fetched_at).isoformat(timespec="minutes"),
            } for a in arts]
            # Claude'a her kaynaktan önce bir haber, sonra kalanlar (çeşitlilik için)
            seen, first, rest = set(), [], []
            for a in arts:
                (rest if a.source in seen else first).append(a)
                seen.add(a.source)
            sample = (first + rest)[:per_event]
            item = {
                "id": ev.id, "score": score, "n_sources": len({a.source for a in arts}), "tickers": list(ev.tickers or []),
                "signals": _signal_text(ev.signals),
                "articles": [{"source_name": names.get(a.source, a.source), "title": a.title,
                              "lead": truncate(a.summary or "", 300),
                              "time": to_ist(a.published_at or a.fetched_at).strftime("%d.%m %H:%M")} for a in sample],
            }
            inputs.append(item)
            by_id[ev.id] = {"event": ev, "score": score, "breakdown": breakdown, "sources": sources,
                            "lead": next((a.summary for a in arts if a.summary), "")}

    report = {
        "date": day.isoformat(),
        "window": {"start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes")},
        "created_at": to_ist(utcnow()).isoformat(timespec="seconds"),
        "generator": {"llm": False, "model": None, "usage": None, "error": None},
        "summary": "",
        "items": [],
    }
    if not inputs:
        report["generator"]["error"] = "Pencerede olay yok"
        return report

    result = None
    if use_llm and (generate or client is not None or llm.has_credentials()):
        try:
            text, ccfg = llm.render_input(day.strftime("%d.%m.%Y"), inputs), cfg.get("claude", {}) or {}
            result = generate(text, ccfg) if generate else llm.generate(text, ccfg, client=client)
        except llm.ReportLLMError as exc:
            log.error("Claude raporu üretilemedi, yalnızca kaynak başlıklarıyla rapor hazırlanıyor: %s", exc)
            report["generator"]["error"] = str(exc)
        except Exception as exc:  # noqa: BLE001 - beklenmeyen hata da raporu engellememeli
            log.exception("Claude çağrısında beklenmeyen hata; rapor kaynak başlıklarıyla hazırlanıyor")
            report["generator"]["error"] = f"{type(exc).__name__}: {exc}"
    elif use_llm:
        report["generator"]["error"] = "ANTHROPIC_API_KEY tanımlı değil"
        log.warning("ANTHROPIC_API_KEY tanımlı değil; rapor Claude olmadan (kaynak başlıklarıyla) hazırlanıyor")

    order = [e["id"] for e in inputs]
    items = _merge_llm(result.data, by_id) if result else []
    if result:
        report["generator"].update(llm=True, model=result.model, usage=result.usage)
        report["summary"] = (result.data.get("gunun_ozeti") or "").strip()
    used = {i for it in items for i in it["event_ids"]}
    for eid in order:  # modelin atladığı (ya da modelsiz) olaylar kaynak başlığıyla eklenir
        if eid not in used:
            items.append(_plain_item([eid], by_id))
    for rank, it in enumerate(items, start=1):
        it["rank"] = rank
    report["items"] = items
    return report


def _merge_llm(data: dict, by_id: dict) -> list[dict]:
    items, used = [], set()
    for raw in data.get("olaylar") or []:
        ids = [i for i in raw.get("olay_idleri") or [] if i in by_id and i not in used]
        if not ids:
            continue
        used.update(ids)
        it = _plain_item(ids, by_id)
        allowed = set(it["tickers"])
        tickers = [t.strip().upper() for t in raw.get("hisseler") or []]
        it.update(
            title=(raw.get("baslik") or it["title"]).strip(),
            summary=(raw.get("ozet") or "").strip(),
            why=(raw.get("neden_onemli") or "").strip(),
            tickers=[t for t in dict.fromkeys(tickers) if _TICKER.match(t) and t in allowed] or it["tickers"],
            llm=True,
        )
        items.append(it)
    return items  # modelin önem sırası korunur


def _plain_item(ids: list[int], by_id: dict) -> dict:
    """Claude olmadan madde: temsilci başlık ve kaynağın kendi kısa girişi."""
    main = by_id[ids[0]]
    sources, tickers, seen = [], [], set()
    for i in ids:
        for src in by_id[i]["sources"]:
            if src["url"] not in seen:
                seen.add(src["url"])
                sources.append(src)
        tickers += [t for t in by_id[i]["event"].tickers or [] if t not in tickers]
    return {
        "event_ids": ids,
        "title": main["event"].title,
        "summary": truncate(main["lead"] or "", 300),
        "why": "",
        "tickers": tickers,
        "score": round(max(by_id[i]["score"] for i in ids), 1),
        "n_sources": len({s["source"] for s in sources}),
        "score_breakdown": main["breakdown"],
        "sources": sources,
        "llm": False,
    }


def save_report(Session: sessionmaker[Session], report: dict, output_dir: str | Path | None = None) -> Path | None:
    with Session.begin() as s:
        s.merge(Report(date=report["date"], created_at=utcnow(), model=report["generator"]["model"] or "",
                       llm=bool(report["generator"]["llm"]), data=report))
    if not output_dir:
        return None
    out = Path(output_dir)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{report['date']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_report(Session: sessionmaker[Session], day: date | str) -> dict | None:
    key = day if isinstance(day, str) else day.isoformat()
    with Session() as s:
        r = s.get(Report, key)
        return r.data if r else None


def live_items(Session: sessionmaker[Session], cfg: dict | None = None, now: datetime | None = None) -> list[dict]:
    """'Şu an öne çıkanlar': son birkaç saatte haber alan olaylar, güncel puana göre (Claude'suz, anlık)."""
    cfg = cfg if cfg is not None else load_report_config()
    live = cfg.get("live", {}) or {}
    now = now or utcnow()
    since = now - timedelta(hours=float(live.get("hours", 6)))
    with Session() as s:
        q = (select(EventRow).where(EventRow.last_seen >= since).order_by(EventRow.score.desc())
             .limit(int(live.get("limit", 15))))
        return [{"id": e.id, "title": e.title, "score": round(e.score, 1), "n_sources": e.n_sources,
                 "tickers": e.tickers or [], "last_seen": to_ist(e.last_seen).isoformat(timespec="minutes")}
                for e in s.scalars(q)]
