"""Toplama: her kaynağı ayrı çalıştırır; biri çökerse diğerleri devam eder."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from .connectors import Connector, SourceConfig
from .http import PoliteClient
from .repository import record_run, save_articles
from .sources import make_connector

log = logging.getLogger(__name__)


@dataclass
class RunResult:
    source_id: str
    ok: bool
    fetched: int = 0
    new: int = 0
    error: str | None = None


def collect_source(cfg: SourceConfig, client: PoliteClient, Session: sessionmaker[Session],
                   connector: Connector | None = None) -> RunResult:
    started = time.monotonic()
    try:
        connector = connector or make_connector(cfg, client)
        articles = connector.fetch()
    except Exception as exc:  # noqa: BLE001 - bir kaynağın hatası diğerlerini durdurmamalı
        err = f"{type(exc).__name__}: {exc}"
        log.error("[%s] çekim başarısız: %s", cfg.id, err)
        with Session.begin() as s:
            record_run(s, cfg.id, ok=False, error=err, duration_ms=int((time.monotonic() - started) * 1000))
        return RunResult(cfg.id, ok=False, error=err)
    with Session.begin() as s:
        new = save_articles(s, articles)
        record_run(s, cfg.id, ok=True, fetched=len(articles), new=new,
                   duration_ms=int((time.monotonic() - started) * 1000))
    log.info("[%s] %d haber alındı, %d yeni", cfg.id, len(articles), new)
    return RunResult(cfg.id, ok=True, fetched=len(articles), new=new)


def collect_all(sources: list[SourceConfig], client: PoliteClient, Session: sessionmaker[Session],
                only: str | None = None) -> list[RunResult]:
    results = []
    for cfg in sources:
        if only and cfg.id != only:
            continue
        if not cfg.enabled and not only:
            continue
        results.append(collect_source(cfg, client, Session))
    return results
