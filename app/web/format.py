"""Şablon yardımcıları: Türkçe tarih/saat, göreli zaman, puan şeridi."""
from __future__ import annotations

from datetime import date, datetime

from ..timeutil import to_ist, utcnow

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

# Puan şeridindeki sinyal adları ve sırası (renkleri site.css'te --sig-* değişkenleri)
SIGNAL_LABELS = {
    "kaynak_sayisi": "Kaynak sayısı",
    "google_trends": "Google Trends",
    "en_cok_okunan": "En çok okunan",
    "wikipedia": "Vikipedi",
    "site_tiklanma": "Site tıklanma",
    "tazelik": "Tazelik",
}


def _dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return to_ist(value)


def uzun_tarih(value) -> str:
    """16 Aralık 2026 Çarşamba"""
    d = value if isinstance(value, date) and not isinstance(value, datetime) else None
    if d is None:
        d = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else _dt(value).date()
    return f"{d.day} {AYLAR[d.month - 1]} {d.year} {GUNLER[d.weekday()]}"


def kisa_tarih(value) -> str:
    """16 Ara"""
    d = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else _dt(value).date()
    return f"{d.day} {AYLAR[d.month - 1][:3]}"


def saat(value) -> str:
    dt = _dt(value)
    return dt.strftime("%H:%M") if dt else ""


def tarih_saat(value) -> str:
    dt = _dt(value)
    return f"{dt.day} {AYLAR[dt.month - 1][:3]} {dt:%H:%M}" if dt else ""


def once(value, now: datetime | None = None) -> str:
    """Göreli zaman: '12 dk önce', '3 sa önce', '2 gün önce'."""
    dt = _dt(value)
    if dt is None:
        return ""
    secs = max(0, ((now or utcnow()) - dt).total_seconds())
    if secs < 60:
        return "az önce"
    if secs < 3600:
        return f"{int(secs // 60)} dk önce"
    if secs < 86400:
        return f"{int(secs // 3600)} sa önce"
    return f"{int(secs // 86400)} gün önce"


def ondalik(value, digits: int = 1) -> str:
    """Türkçe ondalık: 32.6 → '32,6'."""
    try:
        return f"{float(value):.{digits}f}".replace(".", ",")
    except (TypeError, ValueError):
        return str(value)


def _sure(hours: float) -> str:
    if hours < 1:
        return f"{max(1, round(hours * 60))} dakika"
    if hours < 48:
        return f"{round(hours)} saat"
    return f"{round(hours / 24)} gün"


def segments(breakdown: dict | None) -> list[dict]:
    """Puan dökümünü şerit parçalarına çevirir: [{key, label, katki}]."""
    out = []
    for key, label in SIGNAL_LABELS.items():
        b = (breakdown or {}).get(key)
        if b and b.get("katki", 0) > 0:
            out.append({"key": key, "label": label, "katki": float(b["katki"])})
    return out


def sinyal_aciklama(key: str, b: dict) -> str:
    """Döküm satırı için okunur açıklama."""
    ham = b.get("ham")
    if key == "kaynak_sayisi":
        return f"{ham} farklı kaynak yazdı"
    if key == "tazelik":
        return f"son haber {_sure(float(ham))} önce"
    if not isinstance(ham, dict) or not ham:
        return "eşleşme yok" if not b.get("deger") else ""
    if key == "google_trends":
        if ham.get("tur") == "trend_arama":
            return f"Google'da yükselen arama: “{ham.get('arama')}” ({ham.get('trafik'):,}+ arama)".replace(",", ".")
        return f"“{ham.get('kelime')}” aramaları olağanın {ondalik(ham.get('oran'))} katı"
    if key == "en_cok_okunan":
        return "En çok okunanlarda: " + ", ".join(ham.get("listeler", []))
    if key == "wikipedia":
        sayfa = str(ham.get("sayfa", "")).replace("_", " ")
        if ham.get("sicrama"):
            return f"Vikipedi'de “{sayfa}” sayfası olağanın {ondalik(ham.get('sicrama'))} katı okundu"
        return f"Vikipedi'de “{sayfa}” sayfası çok okunanlarda"
    if key == "site_tiklanma":
        return f"{ham.get('tiklama', 0)} tıklama"
    return ""


FILTERS = {
    "uzun_tarih": uzun_tarih,
    "kisa_tarih": kisa_tarih,
    "saat": saat,
    "tarih_saat": tarih_saat,
    "once": once,
    "ondalik": ondalik,
}
