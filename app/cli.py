"""Komut satırı: python -m app <komut>"""
from __future__ import annotations

import argparse
import shutil
import sys

from .collector import collect_all
from .db import init_db
from .logging_setup import setup_logging
from .repository import article_counts, recent_articles, source_statuses
from .sources import load_sources, make_client
from .timeutil import to_ist


def _fmt(dt) -> str:
    return to_ist(dt).strftime("%d.%m %H:%M") if dt else "  —  "


def cmd_collect(args) -> int:
    Session = init_db()
    defaults, sources = load_sources()
    with make_client(defaults) as client:
        results = collect_all(sources, client, Session, only=args.source)
    if args.source and not results:
        print(f"Kaynak bulunamadı: {args.source}", file=sys.stderr)
        return 2
    for r in results:
        status = f"{r.fetched:4d} alındı {r.new:4d} yeni" if r.ok else f"HATA: {r.error}"
        print(f"{r.source_id:12s} {status}")
    return 0 if any(r.ok for r in results) else 1


def cmd_list(args) -> int:
    Session = init_db()
    width = shutil.get_terminal_size((120, 20)).columns
    with Session() as s:
        rows = recent_articles(s, limit=args.limit, source=args.source, hours=args.hours)
    if not rows:
        print("Henüz haber yok. Önce: python -m app collect")
        return 0
    for r in rows:
        line = f"{_fmt(r.published_at or r.fetched_at)}  {r.source:11s}  {r.title}"
        print(line[: width - 1] if not args.urls else line)
        if args.urls:
            print(f"{'':20s}{r.url}")
    return 0


def cmd_sources(args) -> int:
    Session = init_db()
    _, sources = load_sources()
    with Session() as s:
        st = source_statuses(s)
        counts = article_counts(s)
    print(f"{'kaynak':12s} {'tip':13s} {'açık':5s} {'haber':>6s}  {'son başarı':11s} {'hata(ard/top)':13s} son hata")
    for cfg in sources:
        x = st.get(cfg.id)
        err = (x.last_error or "")[:60] if x and x.consecutive_failures else ""
        fails = f"{x.consecutive_failures}/{x.total_failures}" if x else "-"
        print(f"{cfg.id:12s} {cfg.type:13s} {'evet' if cfg.enabled else 'hayır':5s} {counts.get(cfg.id, 0):6d}  "
              f"{_fmt(x.last_success_at) if x else '  —  ':11s} {fails:13s} {err}")
    return 0


def _pipeline():
    from .pipeline import Pipeline

    return Pipeline(init_db())


def _print_stats(st) -> None:
    print(f"işlenen {st.processed}, tekrar {st.duplicates}, gürültü {st.noise}, embedding {st.embedded}, "
          f"olaya eklenen {st.joined}, yeni olay {st.new_events}, birleştirilen olay {st.merged}, "
          f"puanlanan olay {st.rescored}")
    if st.learned_tickers:
        print(f"KAP'tan öğrenilen hisse kodları: {', '.join(st.learned_tickers)}")


def cmd_process(args) -> int:
    _print_stats(_pipeline().process())
    return 0


def cmd_recluster(args) -> int:
    _print_stats(_pipeline().recluster(hours=args.hours))
    return 0


def cmd_events(args) -> int:
    from .repository import top_events

    Session = init_db()
    width = shutil.get_terminal_size((120, 20)).columns
    with Session() as s:
        events = top_events(s, limit=args.limit, hours=args.hours, min_sources=args.min_sources)
    if not events:
        print("Henüz olay yok. Önce: python -m app collect && python -m app process")
        return 0
    print(f"{'puan':>5s} {'kyn':>3s} {'hbr':>3s}  {'son':11s}  {'#':>6s}  başlık")
    for e in events:
        tick = f" [{','.join(e.tickers[:3])}]" if e.tickers else ""
        line = f"{e.score:5.1f} {e.n_sources:3d} {e.n_articles:3d}  {_fmt(e.last_seen):11s}  {e.id:6d}  {e.title}{tick}"
        print(line[: width - 1])
    return 0


def cmd_event(args) -> int:
    from .repository import event_detail

    Session = init_db()
    with Session() as s:
        d = event_detail(s, args.id)
    if not d:
        print(f"Olay bulunamadı: {args.id}", file=sys.stderr)
        return 2
    ev, arts = d
    print(f"#{ev.id}  {ev.title}")
    print(f"puan {ev.score:.1f} | {ev.n_sources} kaynak, {ev.n_articles} haber | "
          f"{_fmt(ev.first_seen)} → {_fmt(ev.last_seen)} | hisseler: {', '.join(ev.tickers) or '-'}")
    print("Neden bu puan?")
    for name, b in sorted((ev.score_breakdown or {}).items(), key=lambda x: -x[1]["katki"]):
        raw = b["ham"] if not isinstance(b["ham"], dict) else ", ".join(f"{k}={v}" for k, v in b["ham"].items())
        print(f"  {name:14s} değer={b['deger']:.2f} ağırlık={b['agirlik']:.2f} katkı={b['katki']:5.1f}  ({raw})")
    print("Zaman çizelgesi:")
    for a in arts:
        dup = " (tekrar)" if a.duplicate_of else ""
        print(f"  {_fmt(a.published_at or a.fetched_at)}  {a.source:11s} {a.title}{dup}")
        print(f"  {'':12s} {a.url}")
    return 0


def cmd_signals(args) -> int:
    from .signals.refresh import SignalRefresher

    Session = init_db()
    defaults, sources = load_sources()
    client = make_client(defaults)
    try:
        st = SignalRefresher(Session, client, sources).run(only=args.only)
    finally:
        client.close()
    print(f"trend arama: {st.trending} | ilgi: {st.interest} kelime | popüler: {st.popular} | "
          f"vikipedi günleri: {', '.join(st.wiki_days) or '-'}")
    for e in st.errors:
        print(f"  HATA {e}", file=sys.stderr)
    if not args.no_rescore:
        _print_stats(_pipeline().process())
    return 0


def cmd_web(args) -> int:
    from .web import run

    run(host=args.host, port=args.port)
    return 0


def cmd_run(args) -> int:
    from .scheduler import run_scheduler

    run_scheduler()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app", description="Finans Haber Radarı")
    parser.add_argument("--log-level", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("collect", help="Kaynaklardan bir kez haber çek")
    p.add_argument("--source", help="Yalnızca bu kaynak (kapalı olsa bile)")
    p.set_defaults(func=cmd_collect)

    p = sub.add_parser("list", help="Son haberleri listele")
    p.add_argument("-n", "--limit", type=int, default=30)
    p.add_argument("--source")
    p.add_argument("--hours", type=float)
    p.add_argument("--urls", action="store_true", help="Linkleri de göster")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("sources", help="Kaynak durumunu göster")
    p.set_defaults(func=cmd_sources)

    p = sub.add_parser("process", help="Yeni haberleri işle: hisse kodu, tekrar temizliği, gruplama, puan")
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("recluster", help="Penceredeki olayları silip yeniden grupla (eşik ayarı için)")
    p.add_argument("--hours", type=float, help="Varsayılan: clustering.yaml window_hours")
    p.set_defaults(func=cmd_recluster)

    p = sub.add_parser("events", help="En yüksek puanlı olayları listele")
    p.add_argument("-n", "--limit", type=int, default=20)
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--min-sources", type=int, default=1)
    p.set_defaults(func=cmd_events)

    p = sub.add_parser("event", help="Olay detayı: kaynaklar, zaman çizelgesi, puan dökümü")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_event)

    p = sub.add_parser("signals", help="Dış sinyalleri yenile (Google Trends, en çok okunan, Vikipedi) ve puanla")
    p.add_argument("--only", choices=["trends", "interest", "popular", "wiki"], help="yalnızca bir sinyal")
    p.add_argument("--no-rescore", action="store_true", help="yeniledikten sonra puanları güncelleme")
    p.set_defaults(func=cmd_signals)
    p = sub.add_parser("web", help="Web sitesini başlat (varsayılan http://0.0.0.0:8000)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_web)
    p = sub.add_parser("run", help="Zamanlayıcıyı başlat (15 dk'da bir toplama)")
    p.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    setup_logging(args.log_level)
    return args.func(args)
