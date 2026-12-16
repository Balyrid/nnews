"""python -m app.report --date bugün [--no-llm] [--json] | --canli"""
from __future__ import annotations

import argparse
import json
import sys

from ..db import init_db
from ..logging_setup import setup_logging
from .builder import build_report, live_items, load_report_config, parse_date, save_report


def print_report(r: dict) -> None:
    g = r["generator"]
    src = f"Claude ({g['model']})" if g["llm"] else "Claude'suz (kaynak başlıkları)"
    print(f"GÜNLÜK RAPOR — {r['date']}   [{src}]")
    print(f"pencere: {r['window']['start']} → {r['window']['end']}")
    if g.get("error"):
        print(f"not: {g['error']}")
    if r["summary"]:
        print(f"\nGünün özeti\n{r['summary']}")
    for it in r["items"]:
        tick = f"  [{', '.join(it['tickers'])}]" if it["tickers"] else ""
        print(f"\n{it['rank']:2d}. {it['title']}{tick}   (puan {it['score']}, {it['n_sources']} kaynak)")
        if it["summary"]:
            print(f"    {it['summary']}")
        if it["why"]:
            print(f"    Neden önemli? {it['why']}")
        for s in it["sources"]:
            print(f"    - {s['source_name']}: {s['url']}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.report", description="Günlük raporu üret")
    p.add_argument("--date", default="bugün", help="bugün | dün | YYYY-MM-DD (varsayılan: bugün)")
    p.add_argument("--no-llm", action="store_true", help="Claude'u çağırma (kaynak başlıklarıyla rapor)")
    p.add_argument("--dry-run", action="store_true", help="kaydetme, yalnızca yazdır")
    p.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yazdır")
    p.add_argument("--gonder", action="store_true",
                   help="kaydettikten sonra Telegram/e-postaya gönder (config/notify.yaml'da kapalı olsa bile)")
    p.add_argument("--paylasim", action="store_true", help="X ve Instagram paylaşım metinlerini yazdır")
    p.add_argument("--canli", action="store_true", help="'Şu an öne çıkanlar' listesini yazdır")
    args = p.parse_args(argv)
    setup_logging()
    Session = init_db()
    cfg = load_report_config()

    if args.canli:
        items = live_items(Session, cfg)
        if args.json:
            print(json.dumps(items, ensure_ascii=False, indent=2))
        for it in items:
            print(f"{it['score']:5.1f} {it['n_sources']:2d} kaynak  {it['title']}")
        return 0

    try:
        day = parse_date(args.date)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    report = build_report(Session, day, cfg=cfg, use_llm=not args.no_llm)
    if not args.dry_run:
        path = save_report(Session, report, cfg.get("output_dir"))
        print(f"Kaydedildi: veritabanı + {path}", file=sys.stderr)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    if args.paylasim:
        from ..captions import captions
        from ..notify import load_notify_config

        ncfg = load_notify_config()
        c = captions(report, ncfg.get("site_url", ""), ncfg.get("captions", {}) or {})
        print("\n--- X dizisi ---")
        for i, post in enumerate(c["x_dizi"], start=1):
            print(f"[{i}] ({len(post)} karakter)\n{post}\n")
        print("--- Instagram ---\n" + c["instagram"])
    if args.gonder and report["items"] and not args.dry_run:
        from ..notify import send_all

        for name, result in send_all(report, force=True).items():
            print(f"{name}: {result}", file=sys.stderr)
    return 0 if report["items"] else 1


if __name__ == "__main__":
    sys.exit(main())
