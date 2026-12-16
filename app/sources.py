"""config/sources.yaml okuma ve connector üretme."""
from __future__ import annotations

from pathlib import Path

import yaml

from .connectors import REGISTRY, Connector, SourceConfig
from .http import PoliteClient
from .settings import get_settings

COMMON_KEYS = {"id", "name", "type", "enabled", "homepage", "interval_minutes", "summary_max_chars", "popular"}


def load_sources(path: Path | None = None) -> tuple[dict, list[SourceConfig]]:
    path = path or get_settings().config_dir / "sources.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = data.get("defaults", {}) or {}
    seen: set[str] = set()
    sources = []
    for raw in data.get("sources", []) or []:
        sid = raw["id"]
        if sid in seen:
            raise ValueError(f"sources.yaml: '{sid}' kimliği birden fazla kez tanımlı")
        seen.add(sid)
        if raw["type"] not in REGISTRY:
            raise ValueError(f"sources.yaml: '{sid}' için bilinmeyen tip '{raw['type']}' (geçerli: {sorted(REGISTRY)})")
        sources.append(
            SourceConfig(
                id=sid,
                name=raw.get("name", sid),
                type=raw["type"],
                enabled=bool(raw.get("enabled", True)),
                homepage=raw.get("homepage", ""),
                interval_minutes=int(raw.get("interval_minutes", defaults.get("interval_minutes", 15))),
                summary_max_chars=int(raw.get("summary_max_chars", defaults.get("summary_max_chars", 300))),
                options={k: v for k, v in raw.items() if k not in COMMON_KEYS},
                popular=list(raw.get("popular") or []),
            )
        )
    return defaults, sources


def make_client(defaults: dict) -> PoliteClient:
    return PoliteClient(
        get_settings().user_agent,
        timeout=float(defaults.get("timeout_seconds", 20)),
        min_delay=float(defaults.get("min_delay_seconds", 2.0)),
        retries=int(defaults.get("retries", 3)),
        respect_robots=bool(defaults.get("respect_robots", True)),
    )


def make_connector(cfg: SourceConfig, client: PoliteClient) -> Connector:
    return REGISTRY[cfg.type](cfg, client)
