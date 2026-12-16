"""Uygulama içi zamanlayıcı (APScheduler): her kaynak kendi aralığında, sırayla çalışır."""
from __future__ import annotations

import logging
from datetime import timedelta

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .collector import collect_source
from .db import init_db
from .sources import load_sources, make_client
from .timeutil import IST, utcnow

log = logging.getLogger(__name__)


def run_scheduler() -> None:
    Session = init_db()
    defaults, sources = load_sources()
    client = make_client(defaults)
    # Tek işçi: düşük kaynak tüketimi ve SQLite yazma çakışması olmaması için
    sched = BlockingScheduler(timezone=IST, executors={"default": ThreadPoolExecutor(1)},
                              job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300})
    for cfg in sources:
        if not cfg.enabled:
            log.info("[%s] devre dışı, atlanıyor", cfg.id)
            continue
        sched.add_job(collect_source, IntervalTrigger(minutes=cfg.interval_minutes),
                      args=[cfg, client, Session], id=f"collect:{cfg.id}", next_run_time=utcnow())
        log.info("[%s] her %d dakikada bir çekilecek", cfg.id, cfg.interval_minutes)
    from .pipeline import Pipeline

    pipeline = Pipeline(Session)

    def process_job() -> None:
        try:
            st = pipeline.process()
            if st.processed:
                log.info("İşleme: %d haber, %d yeni olay, %d olaya eklendi", st.processed, st.new_events, st.joined)
        except Exception:  # noqa: BLE001
            log.exception("İşleme başarısız")

    from .signals.refresh import SignalRefresher, load_signals_config

    sigcfg = load_signals_config()
    refresher = SignalRefresher(Session, client, sources, cfg=sigcfg)

    def signals_job() -> None:
        st = refresher.run()  # her sinyal kendi hatasını yakalar
        log.info("Sinyaller: %d trend, %d ilgi, %d popüler, vikipedi %s%s", st.trending, st.interest, st.popular,
                 st.wiki_days or "-", f" | hatalar: {st.errors}" if st.errors else "")

    sched.add_job(signals_job, IntervalTrigger(minutes=float(sigcfg.get("refresh_minutes", 30))), id="signals",
                  next_run_time=utcnow() + timedelta(minutes=3))
    from .report import build_report, load_report_config, save_report
    from .timeutil import to_ist

    rcfg = load_report_config()

    def report_job() -> None:
        try:
            pipeline.process()  # rapordan hemen önce son haberler işlenir, puanlar tazelenir
            report = build_report(Session, to_ist(utcnow()).date(), cfg=rcfg)
            path = save_report(Session, report, rcfg.get("output_dir"))
            log.info("Günlük rapor hazır: %d madde, Claude=%s → %s", len(report["items"]),
                     report["generator"]["llm"], path)
            if report["items"]:
                from .notify import send_all

                for name, result in send_all(report).items():
                    log.info("Rapor %s: %s", name, result)
        except Exception:  # noqa: BLE001
            log.exception("Günlük rapor üretilemedi")

    def prune_job() -> None:
        from .clicks import prune

        with Session.begin() as s:
            prune(s, days=90)

    sched.add_job(prune_job, CronTrigger(hour=4, minute=10, timezone=IST), id="prune_clicks")

    hh, mm = (int(x) for x in str(rcfg.get("schedule", "08:00")).split(":"))
    # Dizüstü uykudaysa uyanınca 3 saat içinde yine çalışır
    sched.add_job(report_job, CronTrigger(hour=hh, minute=mm, timezone=IST), id="report", misfire_grace_time=3 * 3600)
    # Yeni haber yoksa iş hemen biter (yalnızca puanlar tazelenir)
    sched.add_job(process_job, IntervalTrigger(minutes=5), id="process",
                  next_run_time=utcnow() + timedelta(minutes=1))
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        client.close()
