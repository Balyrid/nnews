# claude.ai artifact sürümü

Site, sunucu olmadan claude.ai'de özel bir sayfa olarak da yaşayabilir:

- **Sayfa** (`artifact/index.html` ve açılış sahnesi için `artifact/three.min.js`, three.js 0.149.0): yalnızca
  gösterir. Verisini artifact'in kendi veritabanından
  canlı okur; yeni veri yazılınca açık sayfa kendiliğinden yenilenir.
- **Görev:** claude.ai'deki zamanlanmış görev her seferinde boş bir makinede başlar, bu depoyu klonlar,
  `scripts/artifact.sh` ile haberleri toplar ve çıkan belgeleri artifact veritabanına yazar.
- **Günlük rapor:** o günün raporu yoksa (07:30'dan sonraki ilk çalışmada) görevdeki Claude yazar.
  `ANTHROPIC_API_KEY` gerekmez; Claude kullanım hakkından harcar.

## Sunucu sürümünden farkları

- Bir zamanlanmış görev en sık saatte bir çalışır; 08:30–17:30 arası yarım saatlik yenileme iki görevle kurulur
  (İstanbul saatiyle `27 8-17 * * *` ve `57 8-16 * * *`, bir tur 2-3 dakika sürdüğü için 3 dakika erken). Hızlı akan kaynaklarda (Investing, Midas) aradaki bazı
  haberler kaçabilir; gece çalışılmayan saatler için de aynısı geçerli.
- Tıklama sayımı, Telegram/e-posta ve paylaşım metinleri yoktur.
- Sayfa paylaşılırsa veriyi yalnızca Claude hesabıyla giriş yapanlar görür.

## Belgeler

| Yol | İçerik |
|---|---|
| `radar/live` | son güncelleme zamanı ve "Şu an öne çıkanlar" |
| `radar/field` | açılış sahnesi: dünden bugüne olayların kimliği, puanı, günün dakikası ve başlığı |
| `radar/index` | arşiv günleri, hisse → olaylar ve rapor maddeleri (30 gün), olay kümeleri |
| `radar/status` | kaynak durumu |
| `events/b<n>` | 100'lük olay kümeleri (olay 512 → `b5`); birleşen olay `{"m": yeni kimlik}` |
| `reports/<YYYY-AA-GG>` | günlük rapor |
| `state/*` | çalıştırmalar arası durum (sıkıştırılmış, vektörsüz); yalnızca sahibi okuyabilir |

Kurallar: `[{"path":"","read":"view","write":"owner"},{"path":"state","read":"owner","write":"owner"}]`

## Bir çalıştırmanın adımları

1. `state`, `radar` ve son 20 `events` kümesi `as_file` ile dosyaya okunur.
2. `scripts/artifact.sh calistir <dosyalar>` durumu geri yükler, toplar, işler ve yazma listesini basar.
   Durum eksik ya da bozuksa hiçbir şey yazmadan durur: boş başlamak olay numaralarını baştan dağıtırdı.
3. `RAPOR GEREKLİ` derse Claude `rapor_girdisi.md`'yi okuyup `rapor.json` yazar, `scripts/artifact.sh rapor`
   çalıştırılır.
4. Basılan her çağrı sırayla `db_write_files` ile yazılır: önce durum, en son `radar/live`.

Yarıda kesilen çalışma: her çağrı ya tümüyle yazılır ya hiç; sonraki çalışma kaldığı yerden sürer. İki çalışma
çakışırsa sürüm denetimi (`ifVersion`) geç kalanı reddeder. Toplama başarısızsa `radar/live` yazılmaz, sayfa
"Veriler güncel değil" uyarısı verir.
