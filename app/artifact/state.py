"""Çalıştırmalar arasında kalıcı durum.

Zamanlanmış görev her seferinde boş bir makinede başlar. Son 48 saatin haberleri, olayları ve sinyal
önbellekleri sıkıştırılıp artifact veritabanına birkaç belge olarak yazılır, sonraki çalıştırma bunları
geri yükler. Vektörler saklanmaz (işleme adımı eksikleri yeniden hesaplar); olay numaralarının sayacı
saklanır, böylece eski bağlantılar başka bir olaya kaymaz.
"""
from __future__ import annotations

import base64
import hashlib
import json
import lzma
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from ..db import init_db

PART_CHARS = 240_000        # belge sınırı 256 KiB
ARTICLE_HOURS = 80          # en uzun besleme ~70 saat geriye gider; daha erken atılan haber yeniden "yeni" sayılır


class StateError(RuntimeError):
    pass


def _cut(now: datetime, hours: float) -> str:
    return (now - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def dump(db: Path, now: datetime, hours: float = 48) -> dict[str, dict]:
    """Veritabanını {belge adı: belge} olarak döndürür."""
    con = sqlite3.connect(db)
    try:
        cut = _cut(now, hours)
        events = "SELECT id FROM events WHERE last_seen >= :cut"
        queries = {
            "articles": f"SELECT * FROM articles WHERE COALESCE(published_at, fetched_at) >= :art "
                        f"OR processed_at IS NULL OR event_id IN ({events})",
            "events": "SELECT * FROM events WHERE last_seen >= :cut",
            "known_tickers": "SELECT * FROM known_tickers",
            "source_status": "SELECT * FROM source_status",
            "trend_interest": "SELECT * FROM trend_interest",
            "trending_searches": "SELECT * FROM trending_searches WHERE last_seen >= :cut",
            "popular_items": "SELECT * FROM popular_items WHERE last_seen >= :cut",
            "wiki_top_views": "SELECT * FROM wiki_top_views",
        }
        tables = {}
        for name, sql in queries.items():
            cur = con.execute(sql, {"cut": cut, "art": _cut(now, ARTICLE_HOURS)})
            tables[name] = {"c": [d[0] for d in cur.description], "r": [list(r) for r in cur]}
        row = con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()
    finally:
        con.close()
    blob = json.dumps({"seq": row[0] if row else 0, "tables": tables}, ensure_ascii=False,
                      separators=(",", ":")).encode()
    packed = base64.b64encode(lzma.compress(blob, preset=6)).decode()
    parts = [packed[i:i + PART_CHARS] for i in range(0, len(packed), PART_CHARS)]
    docs = {f"p{i}": {"d": p} for i, p in enumerate(parts)}
    docs["meta"] = {"parts": len(parts), "sha256": hashlib.sha256(packed.encode()).hexdigest(),
                    "savedAt": now.isoformat(timespec="seconds")}
    return docs


def restore(docs: dict[str, dict], db: Path) -> None:
    """Belgeleri boş bir veritabanına yükler. Eksik ya da bozuk durumda StateError: boş başlamak
    olay numaralarını baştan dağıtır ve eski bağlantıları bozar."""
    meta = docs.get("meta")
    if not meta:
        raise StateError("durum belgesi (state/meta) yok")
    try:
        packed = "".join(docs[f"p{i}"]["d"] for i in range(int(meta["parts"])))
    except KeyError as exc:
        raise StateError(f"durum parçası eksik: {exc}") from exc
    if hashlib.sha256(packed.encode()).hexdigest() != meta["sha256"]:
        raise StateError("durum parçaları birbiriyle uyuşmuyor")
    data = json.loads(lzma.decompress(base64.b64decode(packed)))

    init_db(f"sqlite:///{db}")
    con = sqlite3.connect(db)
    try:
        for name, t in data["tables"].items():
            have = {r[1] for r in con.execute(f"PRAGMA table_info({name})")}
            keep = [i for i, c in enumerate(t["c"]) if c in have]
            if not keep:
                continue
            cols = ", ".join(f'"{t["c"][i]}"' for i in keep)
            con.executemany(f"INSERT INTO {name} ({cols}) VALUES ({', '.join('?' * len(keep))})",
                            [[r[i] for i in keep] for r in t["r"]])
        con.execute("DELETE FROM sqlite_sequence WHERE name = 'events'")
        con.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('events', ?)", (data["seq"],))
        con.commit()
    finally:
        con.close()
