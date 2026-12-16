"""İşleme hattı: hisse kodu çıkarma → tekrar temizliği → embedding → olay gruplama → puanlama."""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import yaml
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from .clustering import Cluster, ClusterConfig, Item, assign
from .clicks import move_clicks
from .db import ArticleEmbedding, ArticleRow, ClickCount, EventRow, KnownTicker
from .embedding import Embedder, from_bytes, make_embedder, to_bytes
from .scoring import EventFacts, load_scoring_config, score_event
from .settings import get_settings
from .signals.compute import compute_signals
from .signals.refresh import load_signals_config
from .textfeat import key_numbers, key_terms, normalize_title, overlap
from .tickers import TickerExtractor, learn_from_kap
from .timeutil import utcnow

log = logging.getLogger(__name__)


def load_clustering_config(path: Path | None = None) -> dict:
    path = path or get_settings().config_dir / "clustering.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@dataclass
class ProcessStats:
    processed: int = 0
    duplicates: int = 0
    noise: int = 0
    embedded: int = 0
    joined: int = 0
    new_events: int = 0
    merged: int = 0
    rescored: int = 0
    learned_tickers: list[str] = field(default_factory=list)


def _item_time(a: ArticleRow) -> datetime:
    return a.published_at or a.fetched_at


def _embed_text(a: ArticleRow, summary_chars: int) -> str:
    if a.summary:
        return f"{a.title}. {a.summary[:summary_chars]}"
    return a.title


class Pipeline:
    def __init__(self, Session: sessionmaker[Session], *, clustering_cfg: dict | None = None,
                 scoring_cfg: dict | None = None, embedder: Embedder | None = None,
                 companies_csv: Path | None = None, signals_cfg: dict | None = None) -> None:
        self.Session = Session
        self.sigcfg = signals_cfg if signals_cfg is not None else load_signals_config()
        self.ccfg = clustering_cfg if clustering_cfg is not None else load_clustering_config()
        self.scfg = scoring_cfg if scoring_cfg is not None else load_scoring_config()
        self.cluster_cfg = ClusterConfig.from_dict(self.ccfg)
        emb_cfg = self.ccfg.get("embedding", {}) or {}
        self.embedder = embedder or make_embedder(emb_cfg)
        self.keep_loaded = bool(emb_cfg.get("keep_loaded", False))
        self.summary_chars = int(emb_cfg.get("summary_chars", 200))
        self.window = timedelta(hours=float(self.ccfg.get("window_hours", 36)))
        merge = self.ccfg.get("merge") or [{"min_centroid": 0.80, "min_lexical": 0.40}]
        if isinstance(merge, dict):
            merge = [merge]
        self.merge_rules = [(float(r["min_centroid"]), float(r["min_lexical"])) for r in merge]
        self.noise_re = [re.compile(p, re.I) for p in self.ccfg.get("noise_patterns", []) or []]
        self.companies_csv = companies_csv or get_settings().config_dir / "bist_companies.csv"

    # ------------------------------------------------------------------ adımlar
    def _extractor(self, s: Session) -> TickerExtractor:
        learned = {k.ticker: k.name for k in s.scalars(select(KnownTicker))}
        return TickerExtractor.from_csv(self.companies_csv, extra=learned)

    def _learn_tickers(self, s: Session, rows: list[ArticleRow], stats: ProcessStats) -> None:
        known = set(s.scalars(select(KnownTicker.ticker)))
        for a in rows:
            if a.source != "matriks":
                continue
            r = learn_from_kap(a.title)
            if r and r[0] not in known:
                s.add(KnownTicker(ticker=r[0], name=r[1], learned_at=utcnow()))
                known.add(r[0])
                stats.learned_tickers.append(r[0])

    def _is_noise(self, title: str) -> bool:
        return any(p.search(title) for p in self.noise_re)

    def process(self, now: datetime | None = None) -> ProcessStats:
        now = now or utcnow()
        since = now - self.window
        stats = ProcessStats()
        with self.Session.begin() as s:
            new_rows = list(s.scalars(select(ArticleRow).where(ArticleRow.processed_at.is_(None))))
            if new_rows:
                self._learn_tickers(s, new_rows, stats)
                s.flush()
                extractor = self._extractor(s)
                self._mark(s, new_rows, extractor, since, now, stats)
                to_cluster = [a for a in new_rows
                              if not a.is_noise and not a.duplicate_of and _item_time(a) >= since]
                self._embed(s, to_cluster, stats)
                self._cluster(s, to_cluster, since, now, stats)
                # tekrarlar asıllarının olayına bağlanır
                for a in new_rows:
                    if a.duplicate_of:
                        orig = s.get(ArticleRow, a.duplicate_of)
                        a.event_id = orig.event_id if orig else None
            stats.rescored = self.rescore(s, now)
        if not self.keep_loaded:
            self.embedder.unload()
        return stats

    def _mark(self, s: Session, rows: list[ArticleRow], extractor: TickerExtractor, since: datetime,
              now: datetime, stats: ProcessStats) -> None:
        """Hisse kodları, gürültü ve aynı kaynaktaki tekrarlar."""
        recent: dict[tuple[str, str], str] = {}
        q = select(ArticleRow.id, ArticleRow.source, ArticleRow.title).where(
            ArticleRow.processed_at.is_not(None), ArticleRow.duplicate_of.is_(None),
            ArticleRow.fetched_at >= since.replace(tzinfo=None))
        for aid, src, title in s.execute(q):
            recent.setdefault((src, normalize_title(title)), aid)
        for a in sorted(rows, key=_item_time):
            a.tickers = extractor.extract(a.title, a.summary)
            a.is_noise = self._is_noise(a.title)
            key = (a.source, normalize_title(a.title))
            if not a.is_noise and key in recent and recent[key] != a.id:
                a.duplicate_of = recent[key]
                stats.duplicates += 1
            else:
                recent.setdefault(key, a.id)
            stats.noise += a.is_noise
            a.processed_at = now
            stats.processed += 1

    def _embed(self, s: Session, rows: list[ArticleRow], stats: ProcessStats) -> None:
        model = self.embedder.name
        have = set(s.scalars(select(ArticleEmbedding.article_id).where(
            ArticleEmbedding.article_id.in_([a.id for a in rows]), ArticleEmbedding.model == model)))
        todo = [a for a in rows if a.id not in have]
        if not todo:
            return
        vecs = self.embedder.embed([_embed_text(a, self.summary_chars) for a in todo])
        for a, v in zip(todo, vecs):
            s.merge(ArticleEmbedding(article_id=a.id, model=model, vector=to_bytes(v)))
        stats.embedded += len(todo)

    def _load_clusters(self, s: Session, since: datetime, exclude: set[str]) -> list[Cluster]:
        """Penceredeki olayları, üyelerinin vektörleriyle yükler (eksik vektörler hesaplanır)."""
        events = list(s.scalars(select(EventRow).where(EventRow.last_seen >= since.replace(tzinfo=None))))
        if not events:
            return []
        ids = [e.id for e in events]
        members = list(s.scalars(select(ArticleRow).where(
            ArticleRow.event_id.in_(ids), ArticleRow.duplicate_of.is_(None), ArticleRow.id.not_in(exclude))))
        self._embed(s, members, ProcessStats())
        vecs = {e.article_id: from_bytes(e.vector) for e in s.scalars(select(ArticleEmbedding).where(
            ArticleEmbedding.article_id.in_([m.id for m in members]),
            ArticleEmbedding.model == self.embedder.name))}
        by_event: dict[int, Cluster] = {}
        for m in sorted(members, key=_item_time):
            if m.id not in vecs:
                continue
            c = by_event.setdefault(m.event_id, Cluster(key=m.event_id))
            c.add(self._item(m, vecs[m.id]))
        return list(by_event.values())

    @staticmethod
    def _item(a: ArticleRow, vec: np.ndarray) -> Item:
        return Item(id=a.id, source=a.source, time=_item_time(a), vec=vec,
                    tickers=frozenset(a.tickers or []), numbers=frozenset(key_numbers(f"{a.title} {a.summary}")),
                    terms=key_terms(a.title))

    def _cluster(self, s: Session, rows: list[ArticleRow], since: datetime, now: datetime,
                 stats: ProcessStats) -> None:
        if not rows:
            return
        clusters = self._load_clusters(s, since, exclude={a.id for a in rows})
        vecs = {e.article_id: from_bytes(e.vector) for e in s.scalars(select(ArticleEmbedding).where(
            ArticleEmbedding.article_id.in_([a.id for a in rows]), ArticleEmbedding.model == self.embedder.name))}
        by_id = {a.id: a for a in rows}
        items = [self._item(a, vecs[a.id]) for a in rows if a.id in vecs]
        results = assign(items, clusters, self.cluster_cfg)
        touched: dict[int, Cluster] = {}
        for item, cluster, _ in results:
            if cluster.key is None:
                ev = EventRow(title=by_id[item.id].title, first_seen=item.time, last_seen=item.time,
                              created_at=now, updated_at=now)
                s.add(ev)
                s.flush()
                cluster.key = ev.id
                stats.new_events += 1
            else:
                stats.joined += 1
            by_id[item.id].event_id = cluster.key
            touched[cluster.key] = cluster
        s.flush()
        changed = self._merge_events(s, clusters, set(touched), stats)
        for eid in changed:
            self.refresh_event(s, eid, now)

    def _merge_events(self, s: Session, clusters: list[Cluster], touched: set[int], stats: ProcessStats) -> set[int]:
        """Bu turda değişen olayları penceredeki diğerleriyle karşılaştırır; bölünmüş olayları birleştirir.

        Özeti yeniden hesaplanması gereken (hâlâ var olan) olay kimliklerini döndürür.
        """
        alive = {c.key: c for c in clusters}
        removed: set[int] = set()
        terms = {k: frozenset().union(*(i.terms for i in c.items)) for k, c in alive.items()}
        for eid in sorted(touched):
            if eid in removed or eid not in alive:
                continue
            a = alive[eid]
            for other_id, b in list(alive.items()):
                if other_id == eid or other_id in removed:
                    continue
                cos = float(a.balanced_centroid @ b.balanced_centroid)
                if cos < min(r[0] for r in self.merge_rules):
                    continue
                lex = overlap(terms[eid], terms[other_id])
                if not any(cos >= rc and lex >= rl for rc, rl in self.merge_rules):
                    continue
                if a.tickers and b.tickers and not (a.tickers & b.tickers):
                    continue
                keep, drop = (other_id, eid) if other_id < eid else (eid, other_id)
                s.execute(update(ArticleRow).where(ArticleRow.event_id == drop).values(event_id=keep))
                move_clicks(s, drop, keep)
                s.delete(s.get(EventRow, drop))
                for item in alive[drop].items:
                    alive[keep].add(item)
                terms[keep] = terms[keep] | terms[drop]
                removed.add(drop)
                alive.pop(drop)
                touched.add(keep)
                stats.merged += 1
                log.info("Olay #%d, #%d ile birleştirildi", drop, keep)
                if drop == eid:
                    break
                a = alive[keep]
        s.flush()
        return touched - removed

    def refresh_event(self, s: Session, event_id: int, now: datetime) -> None:
        """Olayın özet alanlarını üyelerinden yeniden hesaplar."""
        ev = s.get(EventRow, event_id)
        members = list(s.scalars(select(ArticleRow).where(
            ArticleRow.event_id == event_id, ArticleRow.duplicate_of.is_(None))))
        if not ev or not members:
            return
        times = [_item_time(m) for m in members]
        ev.first_seen, ev.last_seen = min(times), max(times)
        ev.n_articles = len(members)
        srcs = Counter(m.source for m in members)
        ev.sources = sorted(srcs)
        ev.n_sources = len(srcs)
        tick = Counter(t for m in members for t in (m.tickers or []))
        ev.tickers = [t for t, _ in tick.most_common()]
        ev.rep_article_id, ev.title = self._representative(s, members)
        ev.updated_at = now

    def _representative(self, s: Session, members: list[ArticleRow]) -> tuple[str, str]:
        """Olay başlığı: her kaynağa eşit ağırlık verilen merkeze en yakın, özetli, veri satırı olmayan haber."""
        if len(members) == 1:
            return members[0].id, members[0].title
        vecs = {e.article_id: from_bytes(e.vector) for e in s.scalars(select(ArticleEmbedding).where(
            ArticleEmbedding.article_id.in_([m.id for m in members]), ArticleEmbedding.model == self.embedder.name))}
        usable = [m for m in members if m.id in vecs]
        if not usable:
            return members[0].id, members[0].title
        per_source: dict[str, list[np.ndarray]] = {}
        for m in usable:
            per_source.setdefault(m.source, []).append(vecs[m.id])
        centroid = np.mean([np.mean(v, axis=0) for v in per_source.values()], axis=0)

        def rank(m: ArticleRow) -> float:
            r = float(vecs[m.id] @ centroid)
            r += 0.08 if m.summary else 0.0
            r -= 0.2 if m.title.startswith("KAP:") else 0.0
            r -= 0.03 * min(4, m.title.count("%") + m.title.count("(Önceki") + m.title.count("(önceki"))
            return r

        best = max(usable, key=rank)
        return best.id, best.title

    def rescore(self, s: Session, now: datetime) -> int:
        since = now - timedelta(hours=48)
        events = list(s.scalars(select(EventRow).where(EventRow.last_seen >= since.replace(tzinfo=None))))
        signals = compute_signals(s, events, self.sigcfg, now) if self.sigcfg else {}
        for ev in events:
            ev.signals = signals.get(ev.id) or None
            facts = EventFacts(n_sources=ev.n_sources, n_articles=ev.n_articles, first_seen=ev.first_seen,
                               last_seen=ev.last_seen, tickers=ev.tickers or [], extra=ev.signals)
            ev.score, ev.score_breakdown = score_event(facts, self.scfg, now)
        return len(events)

    # ------------------------------------------------------------- yeniden kurma
    def recluster(self, hours: float | None = None, now: datetime | None = None) -> ProcessStats:
        """Penceredeki olayları silip baştan gruplar (eşik ayarlarken kullanışlı)."""
        now = now or utcnow()
        since = now - (timedelta(hours=hours) if hours else self.window)
        naive = since.replace(tzinfo=None)
        with self.Session.begin() as s:
            ev_ids = list(s.scalars(select(EventRow.id).where(EventRow.last_seen >= naive)))
            s.execute(update(ArticleRow).where(or_(
                ArticleRow.event_id.in_(ev_ids),
                ArticleRow.published_at >= naive,
                ArticleRow.fetched_at >= naive,
            )).values(event_id=None, processed_at=None, duplicate_of=None))
            for eid in ev_ids:
                s.delete(s.get(EventRow, eid))
            # silinen olayların tıklamaları sahipsiz kalmasın (yeniden kurulan olaylar yeni numara alır)
            if ev_ids:
                s.execute(delete(ClickCount).where(ClickCount.event_id.in_(ev_ids)))
        return self.process(now)
