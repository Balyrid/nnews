"""Google Trends ilgi verisi arka uçları.

- TrendspyBackend: `trendspy` kütüphanesi (pytrends arşivlendiği için onun yerine).
- OfficialTrendsBackend: resmî Google Trends API (alfa) için iskelet. Erişim alındığında doldurulmalı.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Protocol

log = logging.getLogger(__name__)


class TrendsBackend(Protocol):
    def interest(self, keywords: list[str], geo: str, timeframe: str) -> dict[str, list[float]]:
        """Her anahtar kelime için zaman sıralı ilgi serisi (0-100) döndürür. En fazla 5 kelime."""


class TrendspyBackend:
    def __init__(self, request_delay: float = 5.0) -> None:
        self.request_delay = request_delay
        self._client = None

    def _trends(self):
        if self._client is None:
            from trendspy import Trends  # opsiyonel bağımlılık, yalnızca burada yüklenir

            self._client = Trends(request_delay=self.request_delay)
        return self._client

    def interest(self, keywords: list[str], geo: str, timeframe: str) -> dict[str, list[float]]:
        df = self._trends().interest_over_time(keywords[:5], geo=geo, timeframe=timeframe)
        out: dict[str, list[float]] = {}
        for kw in keywords[:5]:
            if kw in df.columns:
                out[kw] = [float(x) for x in df[kw].tolist()]
        time.sleep(self.request_delay)
        return out


class OfficialTrendsBackend:
    """Resmî Google Trends API (alfa) adaptörü iskeleti.

    Google, Trends API'yi 2025'ten itibaren sınırlı alfa erişimiyle sunuyor. Erişim onaylandığında:
      1. GOOGLE_TRENDS_API_KEY ortam değişkenini tanımlayın (.env),
      2. aşağıdaki `interest` metodunu API'nin döndürdüğü zaman serisine göre doldurun,
      3. config/signals.yaml → google_trends.backend: official yapın.
    """

    def __init__(self) -> None:
        self.api_key = os.getenv("GOOGLE_TRENDS_API_KEY", "")

    def interest(self, keywords: list[str], geo: str, timeframe: str) -> dict[str, list[float]]:
        if not self.api_key:
            raise RuntimeError("GOOGLE_TRENDS_API_KEY tanımlı değil")
        raise NotImplementedError("Resmî Google Trends API adaptörü henüz uygulanmadı (alfa erişimi gerekli)")


def make_backend(name: str, request_delay: float) -> TrendsBackend | None:
    if name == "trendspy":
        return TrendspyBackend(request_delay)
    if name == "official":
        return OfficialTrendsBackend()
    if name in ("none", "", None):
        return None
    raise ValueError(f"Bilinmeyen Google Trends backend: {name}")
