"""Sinyal eşleştirme için metin belirteçleri."""
from __future__ import annotations

import re
from collections import Counter
from typing import Iterable

from ..textfeat import fold

_SMALL_STOP = frozenset("ve ile icin bir bu da de mi mu ki en ne cok son yeni gibi olan olarak".split())
# "F-35" → f35, "G 20" → g20, "A321-neo" → a321neo; "F-35 Türkiye" ifadesinde boşluk korunur
_LETTER_DIGIT = re.compile(r"(?<=\b[a-z])[-\s](?=\d)|(?<=\d)-(?=[a-z])")
_TOKEN = re.compile(r"[a-z0-9]+")


def signal_tokens(text: str, stem: int = 5) -> frozenset[str]:
    """Katlanmış, ekleri atılmış (ilk `stem` harf) belirteçler (stem=0: eksiz). 'F-35' → 'f35'."""
    t = re.sub(r"[’'`´][a-z]*", "", fold(text))
    t = _LETTER_DIGIT.sub("", t)
    out = set()
    for w in _TOKEN.findall(t):
        if len(w) < 2 or w in _SMALL_STOP:
            continue
        out.add(w if stem <= 0 or any(c.isdigit() for c in w) else w[:stem])
    return frozenset(out)


class DocFreq:
    """Son haber başlıklarında belirteç belge sıklığı: sık kelimeler tek başına eşleşme sayılmaz."""

    def __init__(self, titles: Iterable[str]) -> None:
        self.n = 0
        self.counts: Counter[str] = Counter()
        for t in titles:
            self.n += 1
            self.counts.update(signal_tokens(t))

    def df(self, token: str) -> float:
        return self.counts[token] / self.n if self.n else 0.0

    def distinctive(self, tokens: Iterable[str], max_df: float) -> set[str]:
        return {t for t in tokens if self.df(t) <= max_df}
