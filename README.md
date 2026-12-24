# Finans Haber Radarı (Türkiye)

Türkiye'deki finans/ekonomi/borsa haberlerini birkaç kaynaktan toplayan, aynı olayı anlatan
haberleri birleştiren, olaylara etki puanı veren ve her sabah günlük rapor yayınlayan site.

İki biçimde çalışır: kendi bilgisayarınızda ya da sunucuda (aşağıdaki kurulum) veya claude.ai'de bir
artifact olarak ([docs/artifact.md](docs/artifact.md)). Kaynak araştırması: [docs/kaynak-kesfi.md](docs/kaynak-kesfi.md).

Yalnızca **başlık, kısa giriş (≤300 karakter) ve link** saklanır; haberlerin tam metni saklanmaz.

## Kurulum

### Docker (önerilen)

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f collector
```

Toplayıcı açılışta tüm kaynakları hemen çeker, sonra her 15 dakikada bir tekrarlar.
Site: http://localhost:8000 (evdeki diğer cihazlardan bilgisayarın IP adresiyle).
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
| `python -m app signals` | Dış sinyalleri yeniler (Trends, en çok okunan, Vikipedi) ve olayları yeniden puanlar |
| `python -m app signals --only wiki` | Tek sinyal: `trends`, `interest`, `popular`, `wiki` |
| `python -m app.report --date bugün` | Günlük raporu üretir, veritabanına ve `data/reports/GGGG-AA-GG.json`'a yazar |
| `python -m app.report --date dün --dry-run` | Raporu kaydetmeden yazdırır (`--json` ile JSON, `--no-llm` ile Claude'suz) |
| `python -m app.report --date bugün --gonder` | Raporu üretir ve Telegram/e-postaya gönderir |
| `python -m app.report --canli` | "Şu an öne çıkanlar" listesi (son 6 saat, anlık puana göre) |
| `python -m app web` | Web sitesini başlatır: http://localhost:8000 |
| `python -m app recluster` | Penceredeki olayları silip yeniden gruplar (eşik ayarlarken) |
| `python -m app run` | Zamanlayıcı: her kaynak 15 dk'da bir çekilir, işleme 5 dk'da, sinyaller 30 dk'da bir; rapor her gün 08:00'de |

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

`config/scoring.yaml` içindeki ağırlıklarla 0–100 arası puan. Her sinyal 0–1 aralığına
normalize edilir, puan ağırlıklı ortalamadır.

| sinyal | varsayılan ağırlık | hesap |
|---|---|---|
| `kaynak_sayisi` | 0.40 | log(1+n) / log(1+cap); varsayılan cap=5 kaynak = tam puan |
| `tazelik` | 0.20 | olayın son haberinden beri geçen süreye göre yarılanma (varsayılan 8 saat) |
| `google_trends` | 0.15 | aşağıdaki iki yoldan yüksek olanı |
| `en_cok_okunan` | 0.15 | olayın bir haberi kaynağın "en çok okunan" listesinde: 1. sıra 0.6, listenin sonu 0.3; birden çok liste birikir |
| `wikipedia` | 0.05 | olayla eşleşen TR Vikipedi sayfasının görüntülenme sıçraması: log2(oran)/3 (2x → 0.33, 8x → 1) |
| `site_tiklanma` | 0.05 | sitede olay sayfasının açılması + kaynak linkine tıklanması, son 24 saat: log(1+n)/log(51) (50 tıklama → 1). Sitenin toplam tıklaması 20'nin altındaysa sinyal hesaba katılmaz |

**Google Trends** iki yoldan gelir:
1. *Trending Now*: Google'ın resmî TR RSS'i (`trends.google.com/trending/rss?geo=TR`). Aramanın
   ayırt edici bir kelimesi olay başlıklarında geçmelidir; "satın alıyor", "ne zaman", tarih gibi genel
   sözler sayılmaz. Aramaya bağlı haber başlıkları da olayın bir haberiyle örtüşüyorsa tam değer alır. Değer arama hacmine göre: 100+ → 0.4, 10K+ → 0.8, 100K+ → 1.
2. *İlgi sıçraması*: `trendspy` ile anahtar kelimeler (`config/signals.yaml` → `keywords`)
   ve günün en çok geçen hisse kodları için son 6 saatin ilgisi / önceki günlerin aynı saatleri.
   1x → 0, 2x → 0.5, ≥3x → 1. Hisse kodu yalnızca o hisseyi içeren olaylarla eşleşir; "HEDEF" gibi
   sıradan kelime olan (`bist_companies.csv`'de belirsiz işaretli) kodlar sorgulanmaz. Sonuçlar
   2 saat önbellekte tutulur, istekler arasında 10 sn beklenir. (`trendspy`'nin `trending_now`
   fonksiyonu bozuk olduğu için Trending Now verisi resmî RSS'ten alınır.) Resmî Google Trends API
   (alfa) için iskelet: `app/signals/trends_backends.py` → `OfficialTrendsBackend`.

**En çok okunanlar** `config/sources.yaml` içinde kaynağın `popular:` alanında tanımlanır
(`type: rss` veya `type: html` + CSS seçici). Şu an: Investing "En Popüler Haberler" RSS'i,
CNBC-e "Trend Haberler" ve Bloomberg HT "En Çok Okunanlar (bugün)" blokları (ana sayfadan;
BHT'nin `/most-read-news` sayfası robots.txt'te yasak olduğu için kullanılmaz).

**Vikipedi**: Wikimedia Pageviews API'nin günlük "en çok görüntülenen 1000 sayfa" listesi kullanılır
(günde 1 istek; sayfa başına sorgu yapılmaz, çünkü API hız sınırına takılıyor). Sıçrama = dünkü
görüntülenme / önceki 7 günün ortalaması (sayfa o gün listede yoksa listenin en düşüğü alınır).
En az 2 kat sıçrama yoksa sinyal 0'dır. Eşleşme: "F-35", "G20" gibi kodlar tek başına yeterli;
diğer sayfalarda sayfa adının tüm kelimeleri olay başlıklarında geçmeli ve en az biri son 36 saatin
başlıklarında nadir olmalı. Tarih sayfaları ve `ignore_titles` listesi yok sayılır. Sınır: yalnızca
ilk 1000'e giren sayfalar görülür.

Sinyal ayarları `config/signals.yaml` içindedir. Bir sinyalin verisi hiç yoksa (ör. kapalıysa ya da
servis erişilemiyorsa) o sinyal hesaba katılmaz ve ağırlığı diğerlerine dağıtılır; verisi varken
eşleşmeyen olay 0 alır. Her olayın puan dökümü ve eşleşme ayrıntısı saklanır
(`python -m app event <id>` → "Neden bu puan?").

### Ağırlık ayarlama

`config/scoring.yaml` → `weights` değerlerini değiştirip `python -m app process` çalıştırın
(yeni haber olmasa da son 48 saatin olayları yeniden puanlanır). Ağırlıkların toplamının 1 olması
gerekmez; oranları önemlidir.

## Günlük rapor

Her gün 08:00'de (İstanbul) zamanlayıcı son 24 saatin olaylarını rapor anına göre yeniden puanlar ve
en önemli 10–15 olayı seçer (`config/report.yaml`: `min_events`, `max_events`, `min_score`).
Claude'a olay başına en fazla 6 haberin **yalnızca başlığı, kısa girişi (≤300 karakter) ve kaynak adı**,
olayın hisse kodları ve sinyal özeti gönderilir. Claude her madde için kendi cümleleriyle kısa bir
başlık, 2–3 cümlelik özet, tek satırlık "Neden önemli?" ve ilgili hisse kodlarını, rapor için de 3–4
cümlelik "Günün özeti"ni yazar. Aynı olayı anlatan iki girdiyi tek maddede birleştirebilir.

- Çıktı JSON şemasıyla sınırlanır (structured outputs). Model: `claude-opus-5-5`, `effort: medium`.
- **Kaynak linkleri modelden değil veritabanından gelir**: her maddede o olaya ait tüm linkler vardır.
  Modelin yazdığı hisse kodları yalnızca olayda gerçekten geçen kodlarla sınırlanır.
- Claude bir isteği güvenlik sınıflandırıcısı yüzünden reddederse istek sunucu tarafında Anthropic'in
  önerdiği başka bir modelle yeniden denenir (`claude.fallbacks: default`; kapatmak için `off`).
- Anahtar yoksa, Claude hata verir ya da reddederse rapor yine üretilir: maddeler olayın temsilci
  başlığı ve kaynağın kendi kısa girişiyle yazılır, `generator.error` alanı nedeni söyler. Modelin
  atladığı olaylar da bu şekilde eklenir.
- Rapor penceresi: tarih D için (D−1 08:00, D 08:00]. Bugünün raporu 08:00'den önce üretilirse pencere
  o ana kadardır. Geçmiş bir günü yeniden üretmek için `--date 2026-12-15`.

Anahtar `.env` dosyasındaki `ANTHROPIC_API_KEY` değişkeninden okunur (`docker compose` bunu otomatik
geçirir). Maliyet kabaca: rapor başına ~4–6 bin girdi ve düşünme dahil birkaç bin çıktı belirteci (günde birkaç sent).

## Web sitesi

`docker compose up -d` iki servis başlatır: `collector` (toplama, işleme, sinyaller, 08:00 raporu) ve
`web` (site, port 8000). Aynı SQLite dosyasını paylaşırlar. Tarayıcıda http://localhost:8000 açın;
evdeki diğer cihazlardan http://<bilgisayarın-ip'si>:8000.

| Sayfa | İçerik |
|---|---|
| `/` | Bugünün raporu (yoksa en son rapor) ve "Şu an öne çıkanlar" (sayfa açıkken 5 dk'da bir yenilenir) |
| `/arsiv`, `/rapor/2026-12-16` | Tarih seçici ve geçmiş raporlar |
| `/olay/82` | Olayın tüm kaynakları, zaman çizelgesi ve "Neden üst sırada?" puan dökümü |
| `/hisse/THYAO` | Hissenin son 30 gündeki olayları ve geçtiği rapor maddeleri |
| `/yonetim` | Kaynak durumu: son başarılı çekim, son 24 saatteki haber sayısı, son hata; dış sinyallerin tazeliği |
| `/paylasim/2026-12-16` | X dizisi ve Instagram açıklaması, kopyala düğmeleriyle (rapor sayfasından bağlantı var) |
| `/api/canli`, `/api/rapor/2026-12-16`, `/api/paylasim/2026-12-16` | Aynı verinin JSON hali |

- Her olayın solundaki sayı etki puanı, altındaki şerit puanın sinyallere göre dağılımıdır
  (kehribar: kaynak sayısı, camgöbeği: Google Trends, gül: en çok okunan, mor: Vikipedi, gri: tazelik).
- Koyu/açık tema sistem ayarını izler; sağ üstteki düğmeyle değiştirilir. Tercih çerezle değil
  tarayıcının yerel deposunda tutulur. Site hiç çerez kullanmaz, fontlar siteyle birlikte sunulur
  (Google Fonts gibi dış istek yok).
- `/yonetim` için `.env` içinde `ADMIN_PASSWORD` verirseniz tarayıcı kullanıcı adı/şifre sorar
  (kullanıcı adı `ADMIN_USER`, varsayılan `admin`). Siteyi ev dışına açacaksanız şifre verin.

### Tıklama sayımı ve gizlilik (KVKK)

Puandaki `site_tiklanma` sinyali sitedeki ilgiden gelir. Sayım kişisel veri tutmayacak şekilde kurulu:

- Çerez, yerel depo kimliği, parmak izi ya da üçüncü taraf analiz aracı yok.
- Olay sayfası açılınca ve bir kaynak linkine tıklanınca tarayıcı `/t` adresine yalnızca olay
  numarasını ve türünü gönderir (`navigator.sendBeacon`).
- Sunucu aynı kişinin tekrarlarını ayıklamak için IP + tarayıcı + olay bilgisini, her gün yeniden
  üretilen ve yalnızca bellekte duran bir tuzla SHA-256'dan geçirir. Tuz gün sonunda atılır; IP ve
  özet ne veritabanına ne loga yazılır. Veritabanında kalan tek şey "olay × saat × tür → sayı"dır.
- Tarayıcısında "Do Not Track" ya da "Global Privacy Control" açık olanlar hiç sayılmaz. Botlar da sayılmaz.
- Sayılar 90 gün sonra silinir (her gece 04:10). Olaylar birleşirse tıklamaları da birleşir.

Bu haliyle sayım tek tek kişileri tanımlamadığı için çerez onay penceresi gerekmez; yine de siteyi
herkese açacaksanız gizlilik metninize bu maddeleri eklemeniz iyi olur.

## Bildirimler ve paylaşım metinleri

Günlük rapor hazır olunca Telegram'a ve/veya e-postaya gönderilebilir. İkisi de varsayılan olarak kapalı.

1. `config/notify.yaml` içinde `telegram.enabled` ve/veya `email.enabled` değerini `true` yapın;
   `site_url`'i sitenin adresine çevirin (mesajlardaki "Raporun tamamı" bağlantısı için).
2. Gizli bilgileri `.env`'e yazın:
   - Telegram: [@BotFather](https://t.me/BotFather)'dan bot açın, `TELEGRAM_BOT_TOKEN`'a token'ı,
     `TELEGRAM_CHAT_ID`'ye sohbet kimliğini ya da `@kanal_adi`'nı yazın (kanalda botu yönetici yapın).
   - E-posta: `SMTP_HOST`, `SMTP_PORT` (587, STARTTLS), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`,
     `SMTP_TO` (virgülle birden çok alıcı). Gmail için normal şifre değil "uygulama şifresi" gerekir.
3. `docker compose up -d collector` ile yeniden başlatın. Rapor 08:00'de üretilince gönderilir.

Elle denemek için:

```bash
python -m app.report --date bugün --gonder
```

`--gonder`, `notify.yaml`'da kapalı olan kanallara da `.env`'de ayarı varsa gönderir. Bir kanal hata
verirse diğeri yine denenir; sonuç ekrana ve loga yazılır (token loglara yazılmaz).

X ve Instagram için hazır metinler Claude kullanmadan rapordan üretilir: sitede `/paylasim/GGGG-AA-GG`,
JSON olarak `/api/paylasim/GGGG-AA-GG`, terminalde `python -m app.report --date bugün --dry-run --paylasim`.
X gönderileri 280 karakteri aşmaz (bağlantı 23 karakter sayılır); Instagram metni 2200 karakteri aşmaz.
Etiketler `config/notify.yaml` → `captions.hashtags`. Otomatik paylaşım yapılmaz; metni kopyalayıp siz paylaşırsınız.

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
  web/           site: app.py (sayfalar), queries.py, format.py (Türkçe tarih/sayı), templates/, static/
  report/        günlük rapor: builder.py (seçim, birleştirme, kayıt), llm.py (Claude çağrısı), __main__.py (CLI)
  signals/       dış sinyaller: refresh.py (ağdan çek, önbelleğe yaz), compute.py (olaylarla eşleştir),
                 trends_backends.py (trendspy / resmî API iskeleti)
  clicks.py      çerezsiz tıklama sayımı
  notify.py      Telegram / e-posta gönderimi
  captions.py    X ve Instagram paylaşım metinleri
  pipeline.py    işleme hattı (tekrar → hisse → embedding → gruplama → puan)
  db.py          SQLAlchemy şeması (SQLite → Postgres'e geçilebilir)
  collector.py   toplama; hatalar kaynak bazında izole
  scheduler.py   APScheduler
  cli.py         python -m app ...
config/
  sources.yaml        kaynaklar
  clustering.yaml     gruplama eşikleri
  scoring.yaml        puan ağırlıkları
  signals.yaml        dış sinyaller ve site tıklaması
  report.yaml         günlük rapor (saat, olay sayısı, Claude modeli)
  notify.yaml         Telegram / e-posta / paylaşım metni ayarları
  bist_companies.csv  hisse kodu sözlüğü
tests/
```

## Carousel

Bir haberden Instagram için 1080×1350 kareler çizer. Metin `carousel/*.json` dosyasında, düzen `sablon.html` içinde, 3D arka plan `sahne.js` içindedir. JSON'daki `nesne` alanı konunun 3D nesnesini seçer (şimdilik `pompa` ve `altin`); yeni konu `sahne.js` içindeki `NESNE`'ye bir işlev eklenerek gelir. En az 4, en çok 6 kare.

```bash
node carousel/ciz.js carousel/benzin.json data/carousel/benzin
```

Playwright gerekir. Henüz saatlik göreve bağlı değildir.

### Gerçekçi 3D sahneler

`carousel/nesneler.py` Blender Cycles ile 35 sahnelik bir altın nesne kitaplığı çizer: pompa, külçe, para, varil, banka, ev, sepet, küre, çip, uçak ve diğerleri. Ekran kartı gerekmez, Python 3.13 ister.

```bash
uv venv -p 3.13 .venv-blender && uv pip install -p .venv-blender/bin/python bpy==5.3.1
.venv-blender/bin/python carousel/nesneler.py benzin1 data/carousel/marka/sahne/benzin1.png 1200 72
```

Nesnelerin üstündeki yazılar `carousel/yazi/` içindeki Poppins ile çizilir (SIL Open Font License 1.1). Logo, marka şablonu ve paylaşım taslakları `carousel/marka/` klasöründedir ve depoya girmez.

Kitaplıkta olmayan bir nesne JSON tarifiyle çizilir; örneği `carousel/studyo/kurallar.json` içindeki `tasarim_ornek`:

```bash
.venv-blender/bin/python carousel/tarif.py tarif.json cikti.jpg 1200 64
```

Bu sahneleri kullanan otomatik sistem için: [Carousel Stüdyosu](docs/artifact.md#carousel-stüdyosu).
