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

- Zamanlanmış görev en sık saatte bir çalışır; şu an her gün 09:00–17:00 arası saat başı (İstanbul saatiyle
  `57 8-16 * * *`, bir tur 2-3 dakika sürdüğü için 3 dakika erken). Hızlı akan kaynaklarda (Investing, Midas) aradaki bazı
  haberler kaçabilir; gece çalışılmayan saatler için de aynısı geçerli.
- Tıklama sayımı, Telegram/e-posta ve paylaşım metinleri yoktur.
- Sayfa paylaşılırsa veriyi yalnızca Claude hesabıyla giriş yapanlar görür.

## Belgeler

| Yol | İçerik |
|---|---|
| `radar/live` | son güncelleme zamanı ve "Şu an öne çıkanlar" |
| `radar/field` | açılıştaki saat: dünden bugüne olayların kimliği, puanı, son haberinin günün kaçıncı dakikası olduğu ve başlığı |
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

## Carousel Stüdyosu

Radardan ayrı, yalnızca sahibinin gördüğü ikinci bir artifact (`carousel/studyo/`). Radar herkese açık olabildiği
için taslaklar ve marka dosyaları oraya konmaz.

- **Sabah taslakları:** 08:30'dan sonraki ilk çalışmada, en az 3 kaynaklı haberlerden Claude'un seçtiği 3 tanesi.
- **İstek üzerine:** "Günün haberleri" sekmesinde her haberin yanında "Carousel yap"; metni sayfanın kendisi Claude'a yazdırır.
- **Sayı denetimi:** kaynak haberlerde geçmeyen sayı taşıyan sabah taslağı reddedilir, düzenleyicide uyarı çıkar
  (`app/artifact/carousel.py` ve `cizim.js` aynı kuralı uygular).
- **Metin kuralları, sahneler, sınırlar:** ikisi için ortak, `carousel/studyo/kurallar.json`.
- **Çizim:** sayfa kareyi 1600×2000 tuvale çizer; hazır görseller önceden Blender ile üretilir (`carousel/nesneler.py`).
- **Sıfırdan görsel:** Claude habere özel nesneyi bir JSON tarifiyle anlatır (yalnızca veri, kod değil), motor onu marka
  stüdyosunda çizer, Claude çizime bakıp düzeltir. Aynı tarifi iki motor okur: sabah kapaklarını Blender
  (`carousel/tarif.py`), sayfadaki "Yeni görsel oluştur" düğmesini tarayıcının ekran kartı çizer
  (`carousel/studyo/motor/motor.js`, three-gpu-pathtracer). Tarif kuralları `kurallar.json` içindeki `tasarim*` alanlarıdır.

| Yol | İçerik |
|---|---|
| `gundem/bugun` | son 24 saatin ilk 30 olayı, haberleri, `taslak_gunu`, `yapilan` |
| `taslak/<gün>-<olay>[-sabah]` | taslak: kareler, açıklama, etiketler, kaynak haberler |
| `nesne/g-…` | sıfırdan üretilen görsel: adı, tarifi, küçük resmi ve dosyasının kimliği; karenin `sahne` alanı bunu gösterir |

Görsel dosyaları artifact'in dosya deposundadır (`assets`). Kullanılan yetkiler: `db`, `assets`, `downloads`, `sample` (`images` açık).

Kural: `[{"path":"","read":"admin","write":"admin"}]`

Göreve `gundem` koleksiyonu da dosya olarak verilirse `calistir`, radar çağrılarından sonra `STÜDYO ÇAĞRISI` basar.
Taslak günüyse önce `CAROUSEL GEREKLİ` der; Claude `carousel.json` yazar, `scripts/artifact.sh carousel` denetleyip
çağrıyı basar. Stüdyodaki bir hata radarı durdurmaz.

Ardından `GÖRSEL GEREKLİ` kapakları ister: Claude tarifleri yazar, `artifact.sh gorsel` önizleme çizer, Claude düzeltir,
`artifact.sh gorsel --son` son hâli çizip `GÖRSEL YÜKLE` listesini basar. Dosyalar `upload_asset` ile yüklenince
`artifact.sh gorsel --kimlik <olay>=<kimlik> …` belgeleri hazırlar. Bir adım başarısız olursa kapak hazır sahneyle kalır.

Çizim motorunu derlemek (npm gerekir): `carousel/studyo/motor/derle.sh` → `data/motor.js`.

Yeni sahne eklemek: `nesneler.py`'ye sahne yaz, çiz, `kurallar.json`'a ekle, `python carousel/studyo/topla.py` ile
dosyaları topla, artifact'i güncelle.
