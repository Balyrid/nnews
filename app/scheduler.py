"""Uygulama içi zamanlayıcı (APScheduler): her kaynak kendi aralığında, sırayla çalışır."""
from __future__ import annotations

import logging

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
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
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        client.close()
