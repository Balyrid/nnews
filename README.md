# Finans Haber Radarı (Türkiye)

Türkiye'deki finans/ekonomi/borsa haberlerini birkaç kaynaktan toplayan, aynı olayı anlatan
haberleri birleştiren, olaylara etki puanı veren ve her sabah günlük rapor yayınlayan site.

> **Durum: Aşama 2** — connector'lar, veritabanı, CLI, tekrar temizliği, hisse kodu çıkarma, olay
> gruplama ve kaynak sayısı + tazelik puanı. Trends/Vikipedi sinyalleri, rapor ve web sitesi sonraki
> aşamalarda gelecek. Kaynak araştırması: [docs/kaynak-kesfi.md](docs/kaynak-kesfi.md).

Yalnızca **başlık, kısa giriş (≤300 karakter) ve link** saklanır; haberlerin tam metni saklanmaz.

## Kurulum

### Docker (önerilen)

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f collector
```

Toplayıcı açılışta tüm kaynakları hemen çeker, sonra her 15 dakikada bir tekrarlar.
Veritabanı `./data/nnews.db`, embedding modeli `./data/models` altındadır.
Konteyner 1000 numaralı kullanıcıyla çalışır; `./data` klasörüne yazamazsa: `sudo chown -R 1000 data`.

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
| `python -m app process` | Yeni haberleri işler: hisse kodu, tekrar temizliği, gruplama, puan |
| `python -m app events -n 20` | Son 24 saatin en yüksek puanlı olayları |
| `python -m app events --min-sources 3 --hours 12` | Yalnızca en az 3 kaynağın yazdığı olaylar |
| `python -m app event 279` | Olay detayı: kaynaklar, zaman çizelgesi, "neden üst sırada?" puan dökümü |
| `python -m app recluster` | Penceredeki olayları silip yeniden gruplar (eşik ayarlarken) |
| `python -m app run` | Zamanlayıcı: her kaynak 15 dk'da bir çekilir, işleme 5 dk'da bir çalışır |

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

## Olay gruplama nasıl çalışır?

Her yeni haber için (`app/pipeline.py`):

1. **Hisse kodları** başlık ve özetten çıkarılır: `THYAO` gibi kodlar, `#ASELS`, KAP satırlarındaki
   `[KODU ]`, şirket adları ("Türk Hava Yolları", "THY"). Sözlük: `config/bist_companies.csv`.
   KAP bildirimlerinde görülen yeni kodlar otomatik öğrenilir (`known_tickers` tablosu).
2. **Gürültü** (devre kesici, fon formları, aracı kurum bültenleri…) saklanır ama gruplanmaz.
   Kalıplar: `config/clustering.yaml → noise_patterns`.
3. **Tekrarlar**: aynı kaynağın aynı başlığı farklı URL ile yeniden yayınlaması tekrar sayılır.
4. **Embedding**: `paraphrase-multilingual-MiniLM-L12-v2` (fastembed/ONNX, torch gerekmez).
   İlk çalıştırmada model `data/models` klasörüne iner (~240 MB).
5. **Gruplama**: son 36 saatteki olaylarla karşılaştırılır. Birleşik benzerlik =
   kosinüs (olay merkezi + en yakın haber) + ortak hisse kodu + ortak ayırt edici sayı (8,1 / 51,28)
   + başlık kelime örtüşmesi − aynı kaynak cezası − zaman farkı cezası. Eşiği geçerse olaya eklenir,
   yoksa yeni olay açılır. Olay kimlikleri sabittir; ikiye bölünmüş olaylar sonradan birleştirilir.

### Eşik ayarlama

Ayarlar `config/clustering.yaml` içindedir. Değiştirdikten sonra:

```bash
python -m app recluster          # son 36 saati yeniden grupla
python -m app events --min-sources 2
RUN_MODEL_TESTS=1 python -m pytest tests/test_clustering_model.py -s   # etiketli çiftlerde doğruluk
```

- Farklı olaylar birleşiyorsa → `threshold` artırın (ör. 0.74).
- Aynı olay bölünüyorsa → `threshold` azaltın ya da `lexical.weight` artırın.

## Puanlama

`config/scoring.yaml` içindeki ağırlıklarla 0–100 arası puan. Şu an çalışan sinyaller:

| sinyal | hesap |
|---|---|
| `kaynak_sayisi` | log(1+n) / log(1+cap); varsayılan cap=5 kaynak = tam puan |
| `tazelik` | olayın son haberinden beri geçen süreye göre yarılanma (varsayılan 8 saat) |

Veri üretmeyen sinyaller (Trends, en çok okunan, Vikipedi, site tıklanma — sonraki aşamalar)
hesaba katılmaz; ağırlıklar mevcut sinyaller arasında yeniden dağıtılır. Her olayın puan dökümü
saklanır (`python -m app event <id>` → "Neden bu puan?").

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
Gruplama/puanlama testleri model indirmeden çalışır; gerçek modelle regresyon testi için
`RUN_MODEL_TESTS=1` verin.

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
  tickers.py     BIST hisse kodu çıkarma
  textfeat.py    Türkçe katlama, ayırt edici sayılar, kelime örtüşmesi
  embedding.py   fastembed (ONNX) / hashing yedek
  clustering.py  artımlı olay gruplama
  scoring.py     etki puanı ve döküm
  pipeline.py    işleme hattı (tekrar → hisse → embedding → gruplama → puan)
  db.py          SQLAlchemy şeması (SQLite → Postgres'e geçilebilir)
  collector.py   toplama; hatalar kaynak bazında izole
  scheduler.py   APScheduler
  cli.py         python -m app ...
config/
  sources.yaml        kaynaklar
  clustering.yaml     gruplama eşikleri
  scoring.yaml        puan ağırlıkları
  bist_companies.csv  hisse kodu sözlüğü
tests/
```
