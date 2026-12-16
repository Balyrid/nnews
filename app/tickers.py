"""BIST hisse kodu çıkarma: koddan (THYAO), KAP satırlarından ve şirket adlarından (Türk Hava Yolları)."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from .textfeat import fold

_KAP_PREFIX = re.compile(r"^KAP:\s*((?:[A-Z0-9]{3,6}\s+)*)\[([A-Z0-9 .]*)\]")
_CODE = re.compile(r"(?<![A-Za-z0-9ÇĞİÖŞÜçğıöşü])([A-Z][A-Z0-9]{3,5})(?:\.E)?(?![A-Za-z0-9ÇĞİÖŞÜçğıöşü])")
_HASHTAG = re.compile(r"#([A-Z][A-Z0-9]{3,5})\b")
# "(Gedik Yatırım)", "(Garanti BBVA Yatırım)" gibi aracı kurum atıfları şirket haberi değildir
_BROKER_ATTR = re.compile(r"\((?:[^()]*\b(?:Yatırım|Menkul|Araştırma|Ekonomi Araştırmalar)\b[^()]*)\)\s*$")
_KAP_COMPANY = re.compile(r"^KAP:\s*([A-Z][A-Z0-9]{3,5})\s+\[\s*\]\s+(.+?\bA\.Ş\.)")


@dataclass
class Company:
    ticker: str
    name: str
    aliases: list[str] = field(default_factory=list)
    ambiguous: bool = False


def _is_mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.6


class TickerExtractor:
    def __init__(self, companies: list[Company]):
        self.companies = {c.ticker: c for c in companies}
        self._alias_ci: list[tuple[re.Pattern, str]] = []
        self._alias_cs: list[tuple[re.Pattern, str]] = []
        for c in companies:
            for alias in {c.name, *c.aliases}:
                alias = alias.strip()
                if not alias:
                    continue
                if alias.isupper() and len(alias) <= 5:  # THY, BİM, TAV, TSKB: büyük harf duyarlı
                    pat = re.compile(rf"(?<![\wÇĞİÖŞÜçğıöşü]){re.escape(alias)}(?![\wÇĞİÖŞÜçğıöşü])")
                    self._alias_cs.append((pat, c.ticker))
                else:
                    pat = re.compile(rf"(?<![a-z0-9]){re.escape(fold(alias))}(?![a-z0-9])")
                    self._alias_ci.append((pat, c.ticker))

    @classmethod
    def from_csv(cls, path: Path, extra: dict[str, str] | None = None) -> "TickerExtractor":
        companies: list[Company] = []
        with path.open(encoding="utf-8") as fh:
            rows = csv.reader((line for line in fh if not line.startswith("#")), delimiter=";")
            next(rows, None)  # başlık
            for row in rows:
                if not row or not row[0].strip():
                    continue
                row += [""] * (4 - len(row))
                companies.append(Company(
                    ticker=row[0].strip().upper(),
                    name=row[1].strip(),
                    aliases=[a for a in row[2].split("|") if a.strip()],
                    ambiguous=row[3].strip() == "1",
                ))
        known = {c.ticker for c in companies}
        for ticker, name in (extra or {}).items():
            if ticker not in known:
                # KAP'tan öğrenilen kodlar: yalnızca kod eşleşmesi, ad eşleşmesi yok; belirsiz say
                companies.append(Company(ticker=ticker, name="", ambiguous=True))
        return cls(companies)

    def known(self, ticker: str) -> bool:
        return ticker in self.companies

    def extract(self, title: str, summary: str = "") -> list[str]:
        found: list[str] = []

        def add(t: str) -> None:
            if t not in found:
                found.append(t)

        # 1) KAP satırları: kodlar köşeli parantezde ya da önünde
        m = _KAP_PREFIX.match(title)
        if m:
            for code in (m.group(1) + " " + m.group(2)).replace(".E", "").split():
                if self.known(code):
                    add(code)
            title = title[m.end():]

        for text in (title, summary or ""):
            if not text:
                continue
            text = _BROKER_ATTR.sub("", text)
            upper_text = _is_mostly_upper(text)
            # 2) #THYAO
            for code in _HASHTAG.findall(text):
                if self.known(code):
                    add(code)
            # 3) Büyük harfli kodlar. Çoğu büyük harf metinde (KAP başlığı vb.) belirsiz kodlar atlanır.
            for code in _CODE.findall(text):
                c = self.companies.get(code)
                if c and not (upper_text and c.ambiguous):
                    add(code)
            # 4) Şirket adları
            folded = fold(text)
            for pat, ticker in self._alias_ci:
                if pat.search(folded):
                    add(ticker)
            for pat, ticker in self._alias_cs:
                if pat.search(text):
                    add(ticker)
        return found


def learn_from_kap(title: str) -> tuple[str, str] | None:
    """'KAP: AKBNK [ ] AKBANK T.A.Ş. ...' → ('AKBNK', 'AKBANK T.A.Ş.'). Fon/portföy satırları elenir."""
    m = _KAP_COMPANY.match(title)
    if not m:
        return None
    name = m.group(2)
    if any(w in name for w in ("PORTFÖY", "FON", "MENKUL", "BORSA İSTANBUL")):
        return None
    return m.group(1), name
