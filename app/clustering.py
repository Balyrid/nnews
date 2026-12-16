"""Olay gruplama: artımlı (incremental) atama. Var olan olaylar korunur; olay kimlikleri sabittir.

Her yeni haber, zaman penceresindeki olaylarla karşılaştırılır:
    benzerlik = a × kosinüs(merkez) + (1 − a) × kosinüs(en yakın üye)
              + ortak hisse kodu bonusu  − çelişen hisse kodu cezası
              + ortak ayırt edici sayı bonusu
              + kelime örtüşmesi (pivotun üstü bonus, altı ceza)
              − aynı kaynaktan ikinci haber cezası (tek kaynağın konu yığınlarını önler)
              − zaman farkı cezası
Eşiği geçen en iyi olaya eklenir, yoksa yeni olay açılır.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .textfeat import overlap


@dataclass
class ClusterConfig:
    threshold: float = 0.70
    centroid_weight: float = 0.5
    balanced_centroid: bool = True
    same_source: float = 0.0
    lexical_weight: float = 0.0
    lexical_pivot: float = 0.25
    shared_ticker: float = 0.08
    ticker_conflict: float = -0.10
    shared_number: float = 0.06
    max_shared_numbers: int = 2
    grace_hours: float = 6.0
    penalty_per_hour: float = 0.01

    @classmethod
    def from_dict(cls, d: dict) -> "ClusterConfig":
        b, t = d.get("bonus", {}) or {}, d.get("time", {}) or {}
        return cls(
            threshold=float(d.get("threshold", cls.threshold)),
            centroid_weight=float(d.get("centroid_weight", cls.centroid_weight)),
            balanced_centroid=bool(d.get("balanced_centroid", cls.balanced_centroid)),
            same_source=float(b.get("same_source", cls.same_source)),
            lexical_weight=float((d.get("lexical", {}) or {}).get("weight", cls.lexical_weight)),
            lexical_pivot=float((d.get("lexical", {}) or {}).get("pivot", cls.lexical_pivot)),
            shared_ticker=float(b.get("shared_ticker", cls.shared_ticker)),
            ticker_conflict=float(b.get("ticker_conflict", cls.ticker_conflict)),
            shared_number=float(b.get("shared_number", cls.shared_number)),
            max_shared_numbers=int(b.get("max_shared_numbers", cls.max_shared_numbers)),
            grace_hours=float(t.get("grace_hours", cls.grace_hours)),
            penalty_per_hour=float(t.get("penalty_per_hour", cls.penalty_per_hour)),
        )

    @property
    def max_bonus(self) -> float:
        return (max(0.0, self.shared_ticker) + max(0.0, self.shared_number) * self.max_shared_numbers
                + max(0.0, self.lexical_weight * (1 - self.lexical_pivot)))


@dataclass
class Item:
    id: str
    source: str
    time: datetime
    vec: np.ndarray
    tickers: frozenset[str] = frozenset()
    numbers: frozenset[str] = frozenset()
    terms: frozenset[str] = frozenset()


@dataclass
class Cluster:
    key: object  # mevcut olay kimliği; yeni olaylar için None
    items: list[Item] = field(default_factory=list)
    _sum: np.ndarray | None = None

    def add(self, item: Item) -> None:
        self.items.append(item)
        self._sum = item.vec.copy() if self._sum is None else self._sum + item.vec

    @property
    def centroid(self) -> np.ndarray:
        assert self._sum is not None
        n = np.linalg.norm(self._sum)
        return self._sum / n if n else self._sum

    @property
    def balanced_centroid(self) -> np.ndarray:
        """Her kaynağa eşit ağırlık veren merkez: tek bir kaynağın çok sayıda satırı merkezi çekmesin."""
        per_source: dict[str, list[np.ndarray]] = {}
        for i in self.items:
            per_source.setdefault(i.source, []).append(i.vec)
        m = np.mean([np.mean(v, axis=0) for v in per_source.values()], axis=0)
        n = np.linalg.norm(m)
        return m / n if n else m

    @property
    def tickers(self) -> set[str]:
        return set().union(*(i.tickers for i in self.items)) if self.items else set()

    @property
    def numbers(self) -> set[str]:
        return set().union(*(i.numbers for i in self.items)) if self.items else set()

    @property
    def sources(self) -> set[str]:
        return {i.source for i in self.items}


def similarity(item: Item, cluster: Cluster, cfg: ClusterConfig) -> tuple[float, dict]:
    member_cos = [float(item.vec @ m.vec) for m in cluster.items]
    best = int(np.argmax(member_cos))
    cos_c = float(item.vec @ (cluster.balanced_centroid if cfg.balanced_centroid else cluster.centroid))
    base = cfg.centroid_weight * cos_c + (1 - cfg.centroid_weight) * member_cos[best]
    parts = {"cos_merkez": cos_c, "cos_uye": member_cos[best]}

    c_tickers = cluster.tickers
    if item.tickers and c_tickers:
        parts["hisse"] = cfg.shared_ticker if item.tickers & c_tickers else cfg.ticker_conflict
    shared_nums = len(item.numbers & cluster.numbers)
    if shared_nums:
        parts["sayi"] = cfg.shared_number * min(shared_nums, cfg.max_shared_numbers)
    if cfg.lexical_weight:
        lex = max(overlap(item.terms, m.terms) for m in cluster.items)
        parts["kelime"] = cfg.lexical_weight * (lex - cfg.lexical_pivot)
    if cfg.same_source and item.source in cluster.sources:
        parts["ayni_kaynak"] = cfg.same_source
    gap_h = min(abs((item.time - m.time).total_seconds()) for m in cluster.items) / 3600
    if gap_h > cfg.grace_hours:
        parts["zaman"] = -cfg.penalty_per_hour * (gap_h - cfg.grace_hours)
    score = base + sum(v for k, v in parts.items() if k not in ("cos_merkez", "cos_uye"))
    return score, parts


class _MemberIndex:
    """Tüm üye vektörlerini tek matriste tutar (hızlı aday eleme için)."""

    def __init__(self, dim: int) -> None:
        self.buf = np.zeros((64, dim), dtype=np.float32)
        self.owner: list[int] = []

    def add(self, vec: np.ndarray, owner: int) -> None:
        n = len(self.owner)
        if n == len(self.buf):
            self.buf = np.vstack([self.buf, np.zeros_like(self.buf)])
        self.buf[n] = vec
        self.owner.append(owner)

    def candidates(self, vec: np.ndarray, cutoff: float) -> list[int]:
        n = len(self.owner)
        if not n:
            return []
        sims = self.buf[:n] @ vec
        hit = np.nonzero(sims >= cutoff)[0]
        return sorted({self.owner[i] for i in hit})


def assign(items: list[Item], clusters: list[Cluster], cfg: ClusterConfig) -> list[tuple[Item, Cluster, float]]:
    """Haberleri (zaman sırasıyla) olaylara atar; gerekirse yeni olay açar. `clusters` yerinde güncellenir."""
    out: list[tuple[Item, Cluster, float]] = []
    if not items:
        return out
    index = _MemberIndex(len(items[0].vec))
    for ci, c in enumerate(clusters):
        for m in c.items:
            index.add(m.vec, ci)
    # Hızlı eleme: en yakın üye kosinüsü + olası en yüksek bonus eşiğe ulaşamıyorsa karşılaştırma yapılmaz
    cutoff = cfg.threshold - cfg.max_bonus
    for item in sorted(items, key=lambda i: i.time):
        best_score, best_ci = -1.0, -1
        for ci in index.candidates(item.vec, cutoff):
            sc, _ = similarity(item, clusters[ci], cfg)
            if sc > best_score:
                best_score, best_ci = sc, ci
        if best_ci >= 0 and best_score >= cfg.threshold:
            clusters[best_ci].add(item)
            out.append((item, clusters[best_ci], best_score))
        else:
            clusters.append(Cluster(key=None))
            best_ci = len(clusters) - 1
            clusters[best_ci].add(item)
            out.append((item, clusters[best_ci], 1.0))
        index.add(item.vec, best_ci)
    return out
