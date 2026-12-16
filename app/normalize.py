"""URL kanonikleştirme, HTML temizleme, kimlik üretimi."""
from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "msclkid", "yclid", "igshid", "mc_cid", "mc_eid",
    "ref", "ref_src", "source", "from", "cmpid", "ito", "amp", "_ga", "spm",
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def canonicalize_url(url: str) -> str:
    url = url.strip()
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    path = parts.path or "/"
    path = re.sub(r"/{2,}", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    if path.endswith("/amp"):
        path = path[: -len("/amp")] or "/"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    query.sort()
    return urlunsplit((scheme, host, path, urlencode(query), ""))


def is_web_url(url: str) -> bool:
    """Yalnızca http(s) ve sunucu adı olan bağlantılar; javascript:, data: vb. reddedilir."""
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def article_id(canonical_url: str) -> str:
    return hashlib.sha1(canonical_url.encode("utf-8")).hexdigest()[:16]


def clean_text(value: str | None) -> str:
    """HTML etiketlerini ve varlıklarını temizler, boşlukları sadeleştirir."""
    if not value:
        return ""
    text = _TAG_RE.sub(" ", value)
    text = html.unescape(html.unescape(text))  # bazı beslemeler çift kodlu
    text = text.replace("\xa0", " ")
    return _WS_RE.sub(" ", text).strip()


def truncate(text: str, max_chars: int) -> str:
    """Kelime sınırında keser; yalnızca kısa giriş saklamak için."""
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"
