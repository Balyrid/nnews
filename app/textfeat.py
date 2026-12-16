"""Türkçe metin yardımcıları: katlama (folding), anahtar sayılar, başlık normalizasyonu."""
from __future__ import annotations

import re

_FOLD = str.maketrans({
    "ı": "i", "İ": "i", "I": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
    "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c", "â": "a", "Â": "a", "î": "i", "û": "u",
})
_APOS = re.compile(r"[’'`´]")
_NON_WORD = re.compile(r"[^0-9a-z%]+")
# 3,6 / 8.1 / %14,16 / 5.039,69 / 450 TL — yıl gibi 4 haneli tam sayılar ayrıca elenir
_NUMBER = re.compile(r"(?<![\w.,])[-+]?(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+[.,]\d+|\d+)(?![\d])")


def fold(text: str) -> str:
    """Türkçe karakterleri ASCII'ye katlar ve küçük harfe çevirir (İ→i, I→i)."""
    return text.translate(_FOLD).lower()


def normalize_title(title: str) -> str:
    """Aynı kaynağın tekrar eden başlıklarını yakalamak için: katlanmış, noktalamasız."""
    t = _APOS.sub("", fold(title))
    return _NON_WORD.sub(" ", t).strip()


def key_numbers(text: str) -> set[str]:
    """Olayı ayırt eden sayılar: ondalıklılar ve büyük sayılar. Yıllar ve küçük tam sayılar elenir.

    "8,1" ve "8.1" aynı kabul edilir; "5.039,69" → "5039.69".
    """
    out: set[str] = set()
    for raw in _NUMBER.findall(text):
        s = raw.lstrip("+-")
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif s.count(".") == 1 and len(s.split(".")[1]) != 3:
            pass  # 8.1 → ondalık
        else:
            s = s.replace(".", "")  # 5.039 → binlik ayraç
        try:
            val = float(s)
        except ValueError:
            continue
        is_int = val == int(val)
        if is_int and (val < 100 or 1900 <= val <= 2100):
            continue
        out.add(f"{val:g}")
    return out


# Olay ayırt etmeyen sık kelimeler (katlanmış biçimde)
STOPWORDS = frozenset("""
ve ile icin bir bu su o da de mi mu ki en daha cok az olarak gore yuzde son yeni ilk iki uc dort bes
ay yil gun hafta saat ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik
tl dolar euro milyon milyar bin trilyon artti dustu yukseldi geriledi ne nasil neden oldu olacak belli
aciklandi acikladi duyurdu kritik iste dev sert buyuk yuksek dusuk gibi kadar sonra once icinde uzere
""".split())
_TOKEN = re.compile(r"[a-z0-9]+")


def key_terms(text: str, stem: int = 5) -> frozenset[str]:
    """Kelime örtüşmesi için: katlanmış, ek atılmış (ilk `stem` harf), sık kelimeler ve yıllar hariç."""
    t = re.sub(r"[’'`´][a-z]*", "", fold(text))
    out = set()
    for w in _TOKEN.findall(t):
        if len(w) < 3 or w in STOPWORDS or w.isdigit():
            continue
        out.add(w[:stem])
    return frozenset(out)


def overlap(a: frozenset[str], b: frozenset[str]) -> float:
    """Örtüşme katsayısı: |A∩B| / min(|A|,|B|)."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))
