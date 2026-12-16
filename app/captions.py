"""X ve Instagram için paylaşım metinleri (rapordan, Claude'suz; yalnızca biçimlendirme)."""
from __future__ import annotations

from .web.format import uzun_tarih

X_LIMIT = 280
X_URL_LEN = 23  # X her bağlantıyı 23 karakter sayar
IG_LIMIT = 2200


def _tags(tickers: list[str], extra: list[str], limit: int = 4) -> list[str]:
    out = [f"#{t}" for t in tickers[:limit]]
    return out + [h for h in extra if h not in out]


def _fit(parts: list[str], url: str | None, limit: int = X_LIMIT) -> str:
    """Parçaları sırayla ekler; sığmayan son parçaları atar, gerekirse ilk parçayı kısaltır."""
    budget = limit - ((X_URL_LEN + 2) if url else 0)
    kept: list[str] = []
    for p in parts:
        if not p:
            continue
        trial = "\n\n".join(kept + [p])
        if len(trial) <= budget:
            kept.append(p)
        elif not kept:
            kept.append(p[: budget - 1].rstrip() + "…")
    text = "\n\n".join(kept)
    return f"{text}\n\n{url}" if url else text


def x_thread(report: dict, site_url: str, cfg: dict) -> list[str]:
    extra = list(cfg.get("hashtags") or [])
    items = report.get("items", [])[: int(cfg.get("x_max_items", 5))]
    head = f"{uzun_tarih(report['date'])}: günün öne çıkan {len(items)} finans haberi"
    posts = [_fit([head, report.get("summary") or "", " ".join(extra)], f"{site_url}/rapor/{report['date']}")]
    for i, it in enumerate(items, start=1):
        tags = " ".join(_tags(it.get("tickers", []), []))
        posts.append(_fit([f"{i}) {it['title']}", it.get("why") or it.get("summary") or "", tags],
                          f"{site_url}/olay/{it['event_ids'][0]}"))
    return posts


def x_item(item: dict, site_url: str, cfg: dict) -> str:
    tags = " ".join(_tags(item.get("tickers", []), list(cfg.get("hashtags") or [])))
    return _fit([item["title"], item.get("why") or item.get("summary") or "", tags],
                f"{site_url}/olay/{item['event_ids'][0]}")


def instagram(report: dict, cfg: dict) -> str:
    items = report.get("items", [])[: int(cfg.get("instagram_max_items", 8))]
    lines = [f"{uzun_tarih(report['date'])}: günün öne çıkan finans haberleri", ""]
    if report.get("summary"):
        lines += [report["summary"], ""]
    tickers: list[str] = []
    for i, it in enumerate(items, start=1):
        lines.append(f"{i}. {it['title']}")
        if it.get("why"):
            lines.append(f"   {it['why']}")
        tickers += [t for t in it.get("tickers", []) if t not in tickers]
    lines += ["", "Kaynak linkleri ve tüm olaylar profildeki bağlantıda.", "",
              " ".join(_tags(tickers, list(cfg.get("hashtags") or []), limit=12))]
    text = "\n".join(lines)
    return text if len(text) <= IG_LIMIT else text[: IG_LIMIT - 1] + "…"


def captions(report: dict, site_url: str, cfg: dict) -> dict:
    return {
        "tarih": report["date"],
        "x_dizi": x_thread(report, site_url, cfg),
        "x_tekil": [{"olay": it["event_ids"][0], "metin": x_item(it, site_url, cfg)} for it in report.get("items", [])],
        "instagram": instagram(report, cfg),
    }
