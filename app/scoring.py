"""Etki puanı: sinyallerin ağırlıklı ortalaması (0-100) ve puan dökümü."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import yaml

from .settings import get_settings


@dataclass
class EventFacts:
    n_sources: int
    n_articles: int
    first_seen: datetime
    last_seen: datetime
    tickers: list[str]
    extra: dict | None = None  # Aşama 3+ sinyallerinin ham değerleri


SignalFn = Callable[[EventFacts, dict, datetime], "tuple[float, float] | None"]  # (ham, normalize)


def sig_kaynak_sayisi(ev: EventFacts, p: dict, now: datetime):
    cap = float(p.get("cap", 5))
    return ev.n_sources, min(1.0, math.log1p(ev.n_sources) / math.log1p(cap))


def sig_tazelik(ev: EventFacts, p: dict, now: datetime):
    age_h = max(0.0, (now - ev.last_seen).total_seconds() / 3600)
    return round(age_h, 2), 0.5 ** (age_h / float(p.get("half_life_hours", 8)))


def _from_extra(name: str) -> SignalFn:
    def fn(ev: EventFacts, p: dict, now: datetime):
        v = (ev.extra or {}).get(name)
        if v is None:
            return None
        if isinstance(v, dict):  # {"value": .., "detail": {..}}
            return v.get("detail") or {}, max(0.0, min(1.0, float(v.get("value", 0.0))))
        return v, max(0.0, min(1.0, float(v)))
    return fn


SIGNALS: dict[str, SignalFn] = {
    "kaynak_sayisi": sig_kaynak_sayisi,
    "tazelik": sig_tazelik,
    "google_trends": _from_extra("google_trends"),
    "en_cok_okunan": _from_extra("en_cok_okunan"),
    "wikipedia": _from_extra("wikipedia"),
    "site_tiklanma": _from_extra("site_tiklanma"),
}


def load_scoring_config(path: Path | None = None) -> dict:
    path = path or get_settings().config_dir / "scoring.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def score_event(ev: EventFacts, cfg: dict, now: datetime) -> tuple[float, dict]:
    weights: dict = cfg.get("weights", {}) or {}
    params: dict = cfg.get("params", {}) or {}
    values = {}
    for name, w in weights.items():
        fn = SIGNALS.get(name)
        if fn is None or not w:
            continue
        r = fn(ev, params.get(name, {}) or {}, now)
        if r is not None:
            values[name] = (r[0], r[1], float(w))
    total_w = sum(w for _, _, w in values.values())
    if not total_w:
        return 0.0, {}
    breakdown = {}
    for name, (raw, val, w) in values.items():
        breakdown[name] = {
            "ham": raw,
            "deger": round(val, 4),
            "agirlik": round(w / total_w, 4),
            "katki": round(100 * val * w / total_w, 2),
        }
    score = round(sum(b["katki"] for b in breakdown.values()), 2)
    return score, breakdown
