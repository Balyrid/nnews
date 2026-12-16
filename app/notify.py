"""Raporu Telegram'a ve e-postaya gönderir (config/notify.yaml ile açılır; gizli bilgiler .env'de)."""
from __future__ import annotations

import html
import logging
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

import httpx
import yaml

from .settings import get_settings
from .web.format import uzun_tarih

log = logging.getLogger(__name__)
TELEGRAM_LIMIT = 4096


def load_notify_config(path: Path | None = None) -> dict:
    path = path or get_settings().config_dir / "notify.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


# ------------------------------------------------------------------ Telegram
def telegram_messages(report: dict, site_url: str, max_items: int = 10) -> list[str]:
    """Telegram HTML mesajları; 4096 karakter sınırına göre bölünmüş."""
    e = html.escape
    blocks = [f"<b>{e(uzun_tarih(report['date']))}</b>"]
    if report.get("summary"):
        blocks.append(e(report["summary"]))
    for it in report.get("items", [])[:max_items]:
        lines = [f"<b>{it['rank']}. {e(it['title'])}</b>"]
        if it.get("summary"):
            lines.append(e(it["summary"]))
        if it.get("why"):
            lines.append(f"<i>Neden önemli?</i> {e(it['why'])}")
        links = [f'<a href="{e(s["url"], quote=True)}">{e(s["source_name"])}</a>' for s in it.get("sources", [])[:6]]
        tickers = " ".join(f"#{t}" for t in it.get("tickers", []))
        lines.append(", ".join(links) + (f"  {tickers}" if tickers else ""))
        blocks.append("\n".join(lines))
    blocks.append(f'<a href="{e(site_url)}/rapor/{report["date"]}">Raporun tamamı</a>')
    msgs, cur = [], ""
    for b in blocks:
        b = b[:TELEGRAM_LIMIT]
        if cur and len(cur) + 2 + len(b) > TELEGRAM_LIMIT:
            msgs.append(cur)
            cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        msgs.append(cur)
    return msgs


def send_telegram(report: dict, cfg: dict, client: httpx.Client | None = None) -> int:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        raise RuntimeError("TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID .env'de tanımlı olmalı")
    t = cfg.get("telegram", {}) or {}
    msgs = telegram_messages(report, cfg.get("site_url", ""), int(t.get("max_items", 10)))
    own = client is None
    client = client or httpx.Client(timeout=20)
    try:
        for m in msgs:
            try:
                r = client.post(f"https://api.telegram.org/bot{token}/sendMessage", json={
                "chat_id": chat, "text": m, "parse_mode": "HTML",
                "disable_web_page_preview": bool(t.get("disable_preview", True))})
            except httpx.HTTPError as exc:  # istisna metni URL'yi (dolayısıyla token'ı) içerebilir
                raise RuntimeError(f"Telegram'a bağlanılamadı ({type(exc).__name__})") from None
            if r.status_code != 200 or not r.json().get("ok"):
                # token URL'de olduğu için hata mesajına URL yazılmaz
                raise RuntimeError(f"Telegram gönderimi başarısız: HTTP {r.status_code} {r.text[:200]}")
    finally:
        if own:
            client.close()
    return len(msgs)


# ------------------------------------------------------------------ e-posta
def email_message(report: dict, cfg: dict) -> EmailMessage:
    m = cfg.get("email", {}) or {}
    site = cfg.get("site_url", "")
    e = html.escape
    msg = EmailMessage()
    msg["Subject"] = (m.get("subject") or "Finans Haber Radarı — {tarih}").format(tarih=uzun_tarih(report["date"]))
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER", "")
    msg["To"] = os.getenv("SMTP_TO", "")

    text = [uzun_tarih(report["date"]), ""]
    if report.get("summary"):
        text += [report["summary"], ""]
    parts = [f"<h2 style=\"margin:0 0 8px\">{e(uzun_tarih(report['date']))}</h2>"]
    if report.get("summary"):
        parts.append(f"<p style=\"font-size:16px\">{e(report['summary'])}</p>")
    for it in report.get("items", []):
        text.append(f"{it['rank']}. {it['title']}")
        if it.get("summary"):
            text.append(f"   {it['summary']}")
        if it.get("why"):
            text.append(f"   Neden önemli? {it['why']}")
        text += [f"   - {s['source_name']}: {s['url']}" for s in it.get("sources", [])] + [""]
        links = ", ".join(f'<a href="{e(s["url"], quote=True)}">{e(s["source_name"])}</a>' for s in it.get("sources", []))
        why = f"<br><i>Neden önemli?</i> {e(it['why'])}" if it.get("why") else ""
        parts.append(f"<h3 style=\"margin:20px 0 4px\">{it['rank']}. {e(it['title'])}</h3>"
                     f"<p style=\"margin:0\">{e(it.get('summary') or '')}{why}</p>"
                     f"<p style=\"margin:4px 0 0;color:#555\">Kaynaklar: {links}</p>")
    text.append(f"Raporun tamamı: {site}/rapor/{report['date']}")
    parts.append(f'<p style="margin-top:24px"><a href="{e(site)}/rapor/{report["date"]}">Raporun tamamı</a></p>')
    msg.set_content("\n".join(text))
    msg.add_alternative("<div style=\"font-family:sans-serif;max-width:640px\">" + "".join(parts) + "</div>",
                        subtype="html")
    return msg


def send_email(report: dict, cfg: dict, smtp_factory=smtplib.SMTP) -> None:
    host, to = os.getenv("SMTP_HOST", ""), os.getenv("SMTP_TO", "")
    if not host or not to:
        raise RuntimeError("SMTP_HOST ve SMTP_TO .env'de tanımlı olmalı")
    msg = email_message(report, cfg)
    with smtp_factory(host, int(os.getenv("SMTP_PORT", "587")), timeout=30) as smtp:
        if (cfg.get("email", {}) or {}).get("starttls", True):
            smtp.starttls()
        if os.getenv("SMTP_USER"):
            smtp.login(os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASSWORD", ""))
        smtp.send_message(msg, to_addrs=[a.strip() for a in to.split(",") if a.strip()])


def send_all(report: dict, cfg: dict | None = None, *, force: bool = False) -> dict[str, str]:
    """Açık kanallara gönderir. Biri hata verse diğeri yine denenir. {kanal: sonuç}"""
    cfg = cfg if cfg is not None else load_notify_config()
    out: dict[str, str] = {}
    needs = {"telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"), "email": ("SMTP_HOST", "SMTP_TO")}
    for name, fn in (("telegram", send_telegram), ("email", send_email)):
        if not (cfg.get(name, {}) or {}).get("enabled"):
            if not force:
                continue
            if not all(os.getenv(k) for k in needs[name]):
                out[name] = "atlandı (.env'de ayarı yok)"
                continue
        try:
            r = fn(report, cfg)
            out[name] = f"gönderildi ({r} mesaj)" if isinstance(r, int) else "gönderildi"
        except Exception as exc:  # noqa: BLE001
            log.error("%s gönderimi başarısız: %s", name, exc)
            out[name] = f"hata: {exc}"
    return out
