import pytest

from app.settings import ROOT
from app.tickers import TickerExtractor, learn_from_kap


@pytest.fixture(scope="module")
def x():
    return TickerExtractor.from_csv(ROOT / "config" / "bist_companies.csv", extra={"MNDRS": "MENDERES TEKSTİL"})


@pytest.mark.parametrize("title,expected", [
    ("HSBC TOASO için 450 TL hedef fiyat belirledi", ["TOASO"]),
    ("Türk Hava Yolları'nın yolcu sayısı arttı", ["THYAO"]),
    ("THY ve Pegasus'tan ortak açıklama", ["PGSUS", "THYAO"]),
    ("Akbank’tan kredi kartı kampanyası", ["AKBNK"]),
    ("#ASELS yükselişte", ["ASELS"]),
    ("Ereğli Demir Çelik ihracatı arttı", ["EREGL"]),
    ("KAP: AKBNK [ ] AKBANK T.A.Ş. Pay Dışında Sermaye", ["AKBNK"]),
    ("KAP: [KUVVA ] BORSA İSTANBUL BISTECH DEVRE KESİCİ UYGULAMASI", ["KUVVA"]),
    ("Günün öne çıkan gelişmeleri: DOHOL, PLTUR, HEKTS", ["DOHOL", "HEKTS"]),
    ("MAVI hisseleri yükseldi", ["MAVI"]),
])
def test_extracts(x, title, expected):
    assert sorted(x.extract(title)) == sorted(expected)


@pytest.mark.parametrize("title", [
    "Gökyüzü mavi, piyasa sakin",          # sıradan kelime
    "Borsada şok düşüş",                    # "Şok Marketler" değil
    "Konya'da yeni fabrika açıldı",         # şehir adı, kod değil
    "Yatırım Fikirleri (Garanti BBVA Yatırım)",  # aracı kurum atfı
    "OPEC ve OECD toplantısı",              # bilinmeyen kısaltmalar
    "PİYASALARDA MAVI GÜN",                 # büyük harfli metinde belirsiz kod
])
def test_no_false_positives(x, title):
    assert x.extract(title) == []


def test_summary_is_scanned(x):
    assert x.extract("Hisse önerileri", "Aselsan ve Tüpraş öne çıktı") == ["ASELS", "TUPRS"]


def test_learn_from_kap():
    assert learn_from_kap("KAP: AKBNK [ ] AKBANK T.A.Ş. Pay Dışında") == ("AKBNK", "AKBANK T.A.Ş.")
    assert learn_from_kap("KAP: ZPY ZCDF [ ] ZİRAAT PORTFÖY ALTINCI SERBEST (TL) FON") is None
    assert learn_from_kap("Fitch Türkiye notunu açıkladı") is None


def test_learned_tickers_match_codes_but_not_in_caps(x):
    assert x.extract("MNDRS hisseleri tavan oldu") == ["MNDRS"]
    assert x.extract("MNDRS HİSSELERİ TAVAN") == []
