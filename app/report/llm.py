"""Claude ile rapor metni üretimi.

Claude'a yalnızca başlıklar, kısa girişler (≤300 karakter), kaynak adları, hisse kodları ve sinyal
özetleri gönderilir; haberlerin tam metni hiçbir yerde yoktur. Çıktı JSON şemasıyla sınırlanır.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass

log = logging.getLogger(__name__)

SYSTEM = """Sen Türkiye piyasalarını izleyen deneyimli bir finans editörüsün. Sana son 24 saatte birden \
fazla haber kaynağının yazdığı olaylar, haber başlıkları ve kısa girişleriyle veriliyor. Bunlardan \
bireysel yatırımcılar için bir sabah bülteni hazırlıyorsun.

Kurallar:
- Türkçe yaz; sade, net, haber dili. Abartı, tavsiye ("al", "sat") ve tahmin ekleme.
- Yalnızca verilen başlık ve girişlerdeki bilgiyi kullan. Rakamları, isimleri ve tarihleri aynen koru; \
verilmemiş bir bilgiyi ekleme. Emin olmadığın ayrıntıyı yazma.
- Kaynak metinleri kopyalama: başlığı ve özeti kendi cümlelerinle yaz.
- Aynı olayı anlatan birden çok girdi varsa onları tek maddede birleştir ve tüm kimliklerini \
`olay_idleri` alanına yaz. Her girdi kimliği tam olarak bir maddede geçmeli.
- Maddeleri önem sırasına göre diz; girdiler zaten puana göre sıralı, bu sırayı ancak güçlü bir \
gerekçe varsa değiştir.
- `baslik`: en fazla 90 karakter. `ozet`: 2-3 cümle. `neden_onemli`: tek cümle; piyasaya, sektöre, \
şirkete veya hane halkına etkisini söyle.
- `hisseler`: yalnızca maddeyle doğrudan ilgili BIST kodları (girdide verilenlerden). Yoksa boş liste.
- `gunun_ozeti`: günün genel tablosunu anlatan 3-4 cümle."""

SCHEMA = {
    "type": "object",
    "properties": {
        "gunun_ozeti": {"type": "string"},
        "olaylar": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "olay_idleri": {"type": "array", "items": {"type": "integer"}},
                    "baslik": {"type": "string"},
                    "ozet": {"type": "string"},
                    "neden_onemli": {"type": "string"},
                    "hisseler": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["olay_idleri", "baslik", "ozet", "neden_onemli", "hisseler"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["gunun_ozeti", "olaylar"],
    "additionalProperties": False,
}


class ReportLLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: dict
    model: str
    usage: dict


def has_credentials() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def render_input(date_label: str, events: list[dict]) -> str:
    """Olay girdilerini Claude için düz metne çevirir."""
    lines = [f"Rapor tarihi: {date_label}", f"Olay sayısı: {len(events)}", ""]
    for e in events:
        head = f"## Olay {e['id']} — puan {e['score']:.0f}, {e['n_sources']} kaynak"
        if e["tickers"]:
            head += f", hisseler: {', '.join(e['tickers'])}"
        lines.append(head)
        if e.get("signals"):
            lines.append(f"Sinyaller: {e['signals']}")
        for a in e["articles"]:
            lead = f" — {a['lead']}" if a["lead"] else ""
            lines.append(f"- [{a['source_name']}, {a['time']}] {a['title']}{lead}")
        lines.append("")
    return "\n".join(lines)


def generate(user_text: str, cfg: dict, client=None) -> LLMResult:
    """Claude'dan şemaya uygun rapor JSON'u ister. Hata/ret durumunda ReportLLMError fırlatır."""
    import anthropic

    client = client or anthropic.Anthropic()
    model = cfg.get("model", "claude-opus-5-5")
    kwargs = dict(
        model=model,
        max_tokens=int(cfg.get("max_tokens", 16000)),
        system=SYSTEM,
        messages=[{"role": "user", "content": user_text}],
        output_config={"effort": cfg.get("effort", "medium"),
                       "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    fallbacks = cfg.get("fallbacks", "default")
    try:
        if fallbacks and fallbacks != "off":
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks=fallbacks,
                                               **kwargs)
        else:
            resp = client.messages.create(**kwargs)
    except anthropic.AuthenticationError as exc:
        raise ReportLLMError(f"Claude API kimlik doğrulama hatası (ANTHROPIC_API_KEY?): {exc}") from exc
    except anthropic.RateLimitError as exc:
        raise ReportLLMError(f"Claude API hız sınırı: {exc}") from exc
    except anthropic.APIStatusError as exc:
        raise ReportLLMError(f"Claude API hatası ({exc.status_code}): {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise ReportLLMError(f"Claude API'ye bağlanılamadı: {exc}") from exc
    except anthropic.APIError as exc:  # yanıt doğrulama vb. diğer SDK hataları
        raise ReportLLMError(f"Claude API hatası: {type(exc).__name__}: {exc}") from exc

    if resp.stop_reason == "refusal":
        cat = getattr(resp.stop_details, "category", None) if resp.stop_details else None
        raise ReportLLMError(f"Claude isteği reddetti (kategori: {cat})")
    if resp.stop_reason == "max_tokens":
        raise ReportLLMError("Yanıt max_tokens sınırında kesildi; config/report.yaml → claude.max_tokens artırın")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReportLLMError(f"Claude yanıtı JSON değil: {exc}") from exc
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    log.info("Claude raporu üretti (%s): %d girdi, %d çıktı belirteci", resp.model, usage["input_tokens"],
             usage["output_tokens"])
    return LLMResult(data=data, model=resp.model, usage=usage)
