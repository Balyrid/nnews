"""Çerezsiz, KVKK uyumlu tıklama sayımı.

- Çerez, localStorage kimliği, parmak izi yok. IP adresi veritabanına ya da loga yazılmaz.
- Aynı kişinin aynı olaya art arda tıklamalarını tek saymak için IP + tarayıcı + olay + tür, her gün
  rastgele üretilen ve yalnızca bellekte duran bir tuzla özetlenir (SHA-256). Tuz gün değişince atılır;
  böylece özetler ertesi gün hiçbir şeyle eşleştirilemez. Saklanan tek şey olay × saat × tür sayısıdır.
- "Do Not Track" (DNT: 1) ya da "Global Privacy Control" (Sec-GPC: 1) gönderen tarayıcılar sayılmaz.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .db import ClickCount, EventRow
from .timeutil import utcnow

KINDS = ("out", "view")
_BOT = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|headless|lighthouse", re.I)


class ClickCounter:
    def __init__(self, Session: sessionmaker[Session], max_seen: int = 200_000) -> None:
        self.Session = Session
        self.max_seen = max_seen
        self._lock = threading.Lock()
        self._day: date | None = None
        self._salt = b""
        self._seen: set[bytes] = set()

    def _rotate(self, today: date) -> None:
        if today != self._day:
            self._day, self._salt, self._seen = today, secrets.token_bytes(32), set()

    def record(self, event_id: int, kind: str, *, ip: str, user_agent: str, dnt: bool = False,
               now: datetime | None = None) -> bool:
        """Tıklamayı sayar; sayılmadıysa (bot, DNT, tekrar, bilinmeyen olay) False döner."""
        if kind not in KINDS or dnt or not user_agent or _BOT.search(user_agent):
            return False
        now = now or utcnow()
        with self._lock:
            self._rotate(now.date())
            key = hashlib.sha256(self._salt + f"{ip}|{user_agent}|{event_id}|{kind}".encode()).digest()[:16]
            if key in self._seen:
                return False
            if len(self._seen) >= self.max_seen:  # bellek sınırı: aşırı trafikte tekrar ayıklama sıfırlanır
                self._seen.clear()
            self._seen.add(key)
        hour = now.replace(minute=0, second=0, microsecond=0)
        with self.Session.begin() as s:
            if s.get(EventRow, event_id) is None:
                return False
            row = s.get(ClickCount, (event_id, hour, kind))
            if row is None:
                s.add(ClickCount(event_id=event_id, hour=hour, kind=kind, count=1))
            else:
                row.count += 1
        return True


def move_clicks(s: Session, src: int, dst: int) -> None:
    """Olaylar birleşince tıklamaları da taşı."""
    for row in list(s.scalars(select(ClickCount).where(ClickCount.event_id == src))):
        target = s.get(ClickCount, (dst, row.hour, row.kind))
        if target is None:
            s.add(ClickCount(event_id=dst, hour=row.hour, kind=row.kind, count=row.count))
        else:
            target.count += row.count
        s.delete(row)


def event_clicks(s: Session, since: datetime) -> dict[int, int]:
    q = select(ClickCount.event_id, func.sum(ClickCount.count)).where(ClickCount.hour >= since) \
        .group_by(ClickCount.event_id)
    return {eid: int(n) for eid, n in s.execute(q)}


def prune(s: Session, days: int = 90) -> None:
    from sqlalchemy import delete

    s.execute(delete(ClickCount).where(ClickCount.hour < utcnow() - timedelta(days=days)))
