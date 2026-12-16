"""Web sitesi (Aşama 5): FastAPI + Jinja2, sunucu tarafında çizilen sayfalar, az JavaScript.

Çerez kullanılmaz; tema tercihi tarayıcının localStorage'ında tutulur.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from ..clicks import ClickCounter
from ..db import EventRow, Report, init_db
from ..report import load_report_config
from ..settings import get_settings
from ..sources import load_sources
from ..tickers import TickerExtractor
from ..timeutil import to_ist, utcnow
from . import format as fmt
from . import queries

log = logging.getLogger(__name__)
HERE = Path(__file__).parent
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TICKER = re.compile(r"^[A-Z][A-Z0-9]{2,5}$")


def create_app(Session: sessionmaker[Session] | None = None) -> FastAPI:
    Session = Session or init_db()
    app = FastAPI(title="Finans Haber Radarı", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters.update(fmt.FILTERS)
    templates.env.globals.update(segments=fmt.segments, sinyal_aciklama=fmt.sinyal_aciklama,
                                 SIGNAL_LABELS=fmt.SIGNAL_LABELS)

    rcfg = load_report_config()
    live_cfg = rcfg.get("live", {}) or {}
    try:
        source_cfgs = load_sources()[1]
    except Exception:  # noqa: BLE001
        source_cfgs = []
    source_names = {c.id: c.name for c in source_cfgs}
    templates.env.globals["source_name"] = lambda sid: source_names.get(sid, sid)
    companies = TickerExtractor.from_csv(get_settings().config_dir / "bist_companies.csv").companies

    def render(request: Request, name: str, status_code: int = 200, **ctx) -> HTMLResponse:
        ctx.setdefault("now", utcnow())
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)

    def live(s: Session):
        return queries.live_events(s, hours=float(live_cfg.get("hours", 6)), limit=int(live_cfg.get("limit", 15)))

    security = HTTPBasic(auto_error=False)

    def admin_auth(creds: HTTPBasicCredentials | None = Depends(security)) -> None:
        user, pw = os.getenv("ADMIN_USER", ""), os.getenv("ADMIN_PASSWORD", "")
        if not pw:  # şifre tanımlı değilse (ev ağı) açık
            return
        ok = creds is not None and secrets.compare_digest(creds.username, user or "admin") \
            and secrets.compare_digest(creds.password, pw)
        if not ok:
            raise HTTPException(401, "Yetkisiz", headers={"WWW-Authenticate": 'Basic realm="radar"'})

    # ------------------------------------------------------------------ sayfalar
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        with Session() as s:
            rep = queries.latest_report(s)
            events = live(s)
        today = to_ist(utcnow()).date().isoformat()
        return render(request, "index.html", report=rep.data if rep else None, live=events, today=today,
                      schedule=rcfg.get("schedule", "08:00"))

    @app.get("/rapor/{day}", response_class=HTMLResponse)
    def report_page(request: Request, day: str):
        if not _DATE.match(day):
            raise HTTPException(404)
        with Session() as s:
            rep = s.get(Report, day)
            dates = queries.report_dates(s)
        if rep is None:
            return render(request, "archive.html", status_code=404, dates=dates, selected=day, missing=True)
        return render(request, "report_page.html", report=rep.data, dates=dates, selected=day)

    @app.get("/arsiv", response_class=HTMLResponse)
    def archive(request: Request, tarih: str | None = None):
        if tarih and _DATE.match(tarih):
            return RedirectResponse(f"/rapor/{tarih}", status_code=303)
        with Session() as s:
            dates = queries.report_dates(s)
        return render(request, "archive.html", dates=dates, selected=None, missing=False)

    @app.get("/olay/{event_id}", response_class=HTMLResponse)
    def event_page(request: Request, event_id: int):
        with Session() as s:
            ev = s.get(EventRow, event_id)
            if ev is None:
                return render(request, "not_found.html", status_code=404,
                              message="Bu olay bulunamadı. Başka bir olayla birleştirilmiş ya da 36 saatten eski olabilir.")
            arts = queries.event_articles(s, event_id)
        return render(request, "event.html", ev=ev, articles=arts)

    @app.get("/hisse")
    def ticker_search(kod: str = ""):
        kod = kod.strip().upper()
        return RedirectResponse(f"/hisse/{kod}" if _TICKER.match(kod) else "/", status_code=303)

    @app.get("/hisse/{ticker}", response_class=HTMLResponse)
    def ticker_page(request: Request, ticker: str):
        t = ticker.upper()
        if t != ticker:
            return RedirectResponse(f"/hisse/{t}", status_code=301)
        if not _TICKER.match(t):
            raise HTTPException(404)
        with Session() as s:
            events = queries.ticker_events(s, t)
            items = queries.ticker_reports(s, t)
        comp = companies.get(t)
        if not events and not items and comp is None:
            return render(request, "not_found.html", status_code=404, message=f"{t} için kayıt yok.")
        return render(request, "ticker.html", ticker=t, company=comp.name if comp else "", events=events, items=items)

    @app.get("/yonetim", response_class=HTMLResponse, dependencies=[Depends(admin_auth)])
    def admin(request: Request):
        with Session() as s:
            statuses, total, last24, newest = queries.source_health(s)
            signals = queries.signal_health(s)
        rows = []
        for c in source_cfgs:
            st = statuses.get(c.id)
            if not c.enabled:
                state = "kapalı"
            elif st is None:
                state = "bekliyor"
            elif st.consecutive_failures:
                state = "hata"
            else:
                state = "çalışıyor"
            rows.append({"cfg": c, "st": st, "state": state, "total": total.get(c.id, 0),
                         "last24": last24.get(c.id, 0), "newest": newest.get(c.id)})
        order = {"hata": 0, "bekliyor": 1, "çalışıyor": 2, "kapalı": 3}
        rows.sort(key=lambda r: order[r["state"]])
        return render(request, "admin.html", rows=rows, signals=signals)

    # ------------------------------------------------------------------ parça ve API
    @app.get("/parca/canli", response_class=HTMLResponse)
    def live_fragment(request: Request):
        with Session() as s:
            events = live(s)
        return render(request, "_live.html", live=events)

    @app.get("/api/canli")
    def api_live():
        with Session() as s:
            events = live(s)
        return [{"id": e.id, "baslik": e.title, "puan": round(e.score, 1), "kaynak_sayisi": e.n_sources,
                 "hisseler": e.tickers or [], "son": to_ist(e.last_seen).isoformat(timespec="minutes"),
                 "url": f"/olay/{e.id}"} for e in events]

    @app.get("/api/rapor/{day}")
    def api_report(day: str):
        with Session() as s:
            rep = s.get(Report, day) if _DATE.match(day) else None
        if rep is None:
            return JSONResponse({"hata": "rapor yok"}, status_code=404)
        return rep.data

    clicks = ClickCounter(Session)

    def _count(eid: int, kind: str, ip: str, ua: str, dnt: bool) -> None:
        try:
            clicks.record(eid, kind, ip=ip, user_agent=ua, dnt=dnt)
        except SQLAlchemyError as exc:  # veritabanı meşgulse (toplayıcı yazıyor) tıklama kaybolur, site etkilenmez
            log.warning("Tıklama kaydedilemedi: %s", type(exc).__name__)

    @app.post("/t", status_code=204)
    async def track(request: Request):
        """Çerezsiz tıklama sayacı (navigator.sendBeacon). Gövde: {"e": olay_id, "k": "out"|"view"}.

        Veritabanı yazımı iş parçacığı havuzunda yapılır; SQLite kilitliyken sayfalar beklemez."""
        try:
            body = json.loads((await request.body())[:200] or b"{}")
            eid, kind = int(body.get("e")), str(body.get("k"))
        except (ValueError, TypeError, AttributeError):
            return Response(status_code=204)
        dnt = request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1"
        ip = request.client.host if request.client else ""
        await run_in_threadpool(_count, eid, kind, ip, request.headers.get("user-agent", ""), dnt)
        return Response(status_code=204)

    from ..captions import captions as make_captions
    from ..notify import load_notify_config

    ncfg = load_notify_config()

    def _captions(day: str):
        with Session() as s:
            rep = s.get(Report, day) if _DATE.match(day) else None
        if rep is None:
            return None
        return make_captions(rep.data, str(ncfg.get("site_url", "")).rstrip("/"), ncfg.get("captions", {}) or {})

    @app.get("/api/paylasim/{day}")
    def api_captions(day: str):
        c = _captions(day)
        return c if c else JSONResponse({"hata": "rapor yok"}, status_code=404)

    @app.get("/paylasim/{day}", response_class=HTMLResponse)
    def captions_page(request: Request, day: str):
        c = _captions(day)
        if c is None:
            raise HTTPException(404)
        return render(request, "captions.html", c=c, day=day)

    @app.get("/saglik")
    def health():
        return {"durum": "ok", "zaman": to_ist(utcnow()).isoformat(timespec="seconds")}

    @app.exception_handler(404)
    async def not_found(request: Request, exc):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"hata": "bulunamadı"}, status_code=404)
        return render(request, "not_found.html", status_code=404, message="Aradığınız sayfa yok.")

    return app


def run(host: str = "0.0.0.0", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run(create_app(), host=host, port=port, proxy_headers=True, log_level="info")


__all__ = ["create_app", "run"]
