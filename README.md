# Finans Haber Radarı (Türkiye)

Türkiye'deki finans/ekonomi/borsa haberlerini birkaç kaynaktan toplayan, aynı olayı anlatan
haberleri birleştiren, olaylara etki puanı veren ve her sabah günlük rapor yayınlayan site.

> **Durum: Aşama 1** — connector'lar, veritabanı, CLI. Gruplama, puanlama, rapor ve web sitesi
> sonraki aşamalarda gelecek. Kaynak araştırması: [docs/kaynak-kesfi.md](docs/kaynak-kesfi.md).

Yalnızca **başlık, kısa giriş (≤300 karakter) ve link** saklanır; haberlerin tam metni saklanmaz.

## Kurulum

### Docker (önerilen)

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f collector
```

Toplayıcı açılışta tüm kaynakları hemen çeker, sonra her 15 dakikada bir tekrarlar.
Veritabanı `./data/nnews.db` dosyasındadır.

Komutları konteyner içinde çalıştırmak için:

```bash
docker compose exec collector python -m app list
```

### Yerel (Python 3.11+)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

## Komutlar

| Komut | Ne yapar |
|---|---|
| `python -m app collect` | Açık kaynakların hepsinden bir kez çeker |
| `python -m app collect --source matriks` | Tek bir kaynaktan çeker (kapalı olsa bile) |
| `python -m app list -n 30` | Son 30 haberi listeler (İstanbul saatiyle) |
| `python -m app list --source cnbce --hours 6 --urls` | Filtreli liste, linklerle birlikte |
| `python -m app sources` | Kaynak durumu: son başarılı çekim, hata sayısı, son hata |
| `python -m app run` | Zamanlayıcı (APScheduler): her kaynak 15 dk'da bir |

Zamanlayıcı yerine cron kullanmak isterseniz: [deploy/crontab.example](deploy/crontab.example).

## Yeni kaynak ekleme

`config/sources.yaml` dosyasına bir kayıt eklemeniz yeterli. Kod değişikliği gerekmez.

RSS beslemesi olan bir site:

```yaml
  - id: dunya
    name: Dünya Gazetesi
    homepage: https://www.dunya.com/
    type: rss
    enabled: true
    feeds:
      - https://www.dunya.com/rss
    # naive_timezone: Europe/Istanbul   # tarihlerde saat dilimi yoksa
```

Kullanılabilir connector tipleri:

| tip | ne için | zorunlu alanlar |
|---|---|---|
| `rss` | RSS/Atom beslemeleri | `feeds` (liste) |
| `matriks_html` | Matriks haber tablosu | `url` |
| `wp_json` | WordPress REST API (ör. Midas) | `url` |
| `x_api` | X API v2 (ücretli, anahtar gerekir) | `username`, `bearer_token_env` |
| `playwright` | JS ile yüklenen sayfalar | `url`, `item_selector`, `title_selector`, `link_selector` |

Yeni bir site tipi gerekiyorsa `app/connectors/` altında `Connector` sınıfından türeyen bir sınıf
yazıp `app/connectors/__init__.py` içindeki `REGISTRY`'ye ekleyin.

## Kibarlık kuralları

- Her istekte tanımlayıcı bir User-Agent gönderilir (`USER_AGENT` ile değiştirilebilir).
- Aynı sunucuya ardışık istekler arasında en az 2 sn beklenir (`min_delay_seconds`).
- robots.txt'e uyulur. robots.txt okunamıyorsa (ör. Cloudflare engeli) izin verilmiş sayılır ve
  loglanır.
- 429/5xx ve ağ hatalarında artan beklemeyle yeniden denenir. Bir kaynak çökerse diğerleri
  çalışmaya devam eder; hata `python -m app sources` çıktısında görünür.

## Testler

```bash
python -m pytest
```

Connector testleri, kaynaklardan alınmış gerçek yanıtlarla çalışır (`tests/fixtures/`).

## Yedekleme

Tüm veri tek bir SQLite dosyasındadır. Çalışırken güvenli yedek almak için:

```bash
sqlite3 data/nnews.db ".backup 'data/yedek-$(date +%F).db'"
```

## Proje yapısı

```
app/
  connectors/    kaynak başına connector (rss, matriks_html, wp_json, x_api, playwright)
  http.py        kibar HTTP istemcisi (UA, bekleme, robots, yeniden deneme)
  normalize.py   URL kanonikleştirme, HTML temizleme
  db.py          SQLAlchemy şeması (SQLite → Postgres'e geçilebilir)
  collector.py   toplama; hatalar kaynak bazında izole
  scheduler.py   APScheduler
  cli.py         python -m app ...
config/sources.yaml
tests/
```
