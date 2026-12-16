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

    p = sub.add_parser("run", help="Zamanlayıcıyı başlat (15 dk'da bir toplama)")
    p.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    setup_logging(args.log_level)
    return args.func(args)
