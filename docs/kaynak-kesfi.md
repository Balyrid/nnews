# Kaynak keşfi (16.12.2026)

Testler bir bulut veri merkezi IP'sinden yapıldı. Cloudflare korumalı sitelerde (ekonomim
HTML, Fintables, Investing HTML) ev IP'sinden sonuç farklı olabilir.

| # | Kaynak | RSS / Atom | Sayfa yapısı / JSON | robots.txt | Popüler liste | Önerilen yöntem |
|---|--------|-----------|---------------------|------------|---------------|-----------------|
| 1 | Investing.com TR | **Var**: `/rss/news.rss` (Tüm Haberler) + kategori beslemeleri (`news_25` Borsa, `news_14` Ekonomi …). Her biri yalnızca **10 öğe**, özet yok, saat dilimsiz tarih (GMT) | `/news` HTML → 403 (bot koruması) | robots.txt → 403 (okunamadı) | **Var**: `/rss/news_285.rss` "En Popüler Haberler" beslemesi | **rss** (birden fazla kategori beslemesi, 15 dk) |
| 2 | ekonomim | **Var**: `/rss` (26 öğe, description + category) | Ana sayfa → Cloudflare "Just a moment" | Cloudflare arkasında, okunamadı | Ana sayfa erişilemedi | **rss** |
| 3 | CNBC-e | **Var**: `/rss` (251 öğe, description + category) + Google News sitemap `/newsmap.xml` | Statik HTML (sunucu render) | Haberlere izin var; yalnızca `/borsa/kap-haberleri`, `/ara` yasak | **Var**: ana sayfada "TREND HABERLER" bloğu (statik HTML) | **rss** + popüler için **html** (ana sayfa) |
| 4 | Bloomberg HT | **Var**: `/rss` (~50 öğe, description + category) + `/sitemap_google_news.xml` (138 öğe) | Statik HTML | Haberlere izin var; `/most-read-news`, `/infinite/*` yasak | **Var**: ana sayfada "En Çok Okunanlar" (bugün/hafta sekmeleri). Ayrı uç nokta robots ile yasak → yalnızca ana sayfadan | **rss** + popüler için **html** (ana sayfa) |
| 5 | Matriks Haberler | Yok | **Statik HTML** tablo (Tarih / Saat / Konu + link), sayfada ~430 satır, kategoriler: Genel, Siyasi, Makro, Şirket, KAP… | `Allow: /` | Yok | **html** (selectolax). KAP satırları ayrıca etiketlenebilir |
| 6 | Matriks Haber (X) | — | X API ücretli, sayfa JS + giriş duvarı | — | — | **atla** (Matriks sitesi aynı akışı veriyor). Opsiyonel API-anahtarlı connector iskeleti, varsayılan kapalı |
| 7 | Midas Keşfet | `/feed/` var ama kampanya/çekiliş duyuruları (haber değil); `/kesfet/feed/` boş | `/kesfet/` HTML → 403. Haber akışı "Midas'ın Kulakları": **WordPress REST JSON** `/wp-json/wp/v2/midas-ears` çalışıyor (başlık, tarih, link, özet) | `wp-json` yasak değil; `/tag/`, arama yasak | Yok | **json** (`wp-json/wp/v2/midas-ears`) |
| 8 | Fintables Akış | Bulunamadı | Cloudflare challenge (403); sayfa büyük olasılıkla JS (SPA) | Cloudflare arkasında, okunamadı | Bilinmiyor | **playwright** (opsiyonel, varsayılan kapalı) — ev IP'sinden ilk çalıştırmada denenir; Cloudflare geçilemezse **atla** |

## Notlar
- **Hemen çalışan 6 kaynak**: Investing (RSS), ekonomim (RSS), CNBC-e (RSS), Bloomberg HT (RSS),
  Matriks (HTML), Midas (JSON) → "30 dk içinde en az 5 kaynak" kriteri karşılanabilir.
- **En çok okunan sinyali**: Investing `news_285.rss` beslemesi, Bloomberg HT ve CNBC-e ana sayfaları
  (statik HTML). Diğerlerinde bulunamadı/erişilemedi.
- Investing beslemesinde tarih saat dilimsiz → UTC kabul edilip Europe/Istanbul'a çevrilecek
  (fixture ile doğrulanacak).
- Matriks akışında çok sayıda KAP bildirimi var (fon formları vb.). Gürültüyü azaltmak için
  `KAP:` önekli satırlar düşük ağırlıkla alınacak ya da yapılandırmadan filtrelenebilecek.
- Kibarlık: tüm kaynaklar 15 dk aralıkla, kaynak başına tek istek (+ popüler için bir istek),
  istekler arası bekleme ve robots.txt kontrolü.

## Ek: Aşama 3 sinyal kaynakları (16.12.2026)

| Sinyal | Uç nokta | Durum |
|---|---|---|
| Google Trends – Trending Now | `https://trends.google.com/trending/rss?geo=TR` (resmî RSS, `ht:` ad alanı: `approx_traffic`, `news_item_title`) | Çalışıyor, ~10 arama |
| Google Trends – ilgi | `trendspy` `interest_over_time` (en fazla 5 kelime/istek) | Çalışıyor. `trending_now` bozuk (TypeError) → RSS kullanılıyor |
| Investing en popüler | `https://tr.investing.com/rss/news_285.rss` | 10 haber |
| CNBC-e trend haberler | ana sayfa `.trend-news a[href]` | 5 haber, mutlak URL |
| Bloomberg HT en çok okunanlar | ana sayfa `div.tab-content[data-id="tab-today"] a[href]` | 5 haber, göreli URL. `/most-read-news` robots.txt'te yasak |
| TR Vikipedi | `wikimedia.org/api/rest_v1/metrics/pageviews/top/tr.wikipedia/all-access/YYYY/MM/DD` | Günde 1 istek. Sayfa başına uç nokta bu IP'den sık 429 veriyor, kullanılmıyor |
