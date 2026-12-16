from app.textfeat import fold, key_numbers, key_terms, normalize_title, overlap


def test_fold():
    assert fold("İŞÇİ Ağıl ÇÖĞÜŞ") == "isci agil cogus"


def test_key_numbers():
    assert key_numbers("yıllık %8,1 reel düştü") == {"8.1"}
    assert key_numbers("reel olarak yıllık -8.1% (önceki ay: -6.6%)") == {"8.1", "6.6"}
    assert key_numbers("KOSPI 5.039,69 puandan") == {"5039.69"}
    assert key_numbers("12.500 puan") == {"12500"}
    assert key_numbers("2027 yılında 2 milyar dolar, 3 ay") == set()  # yıllar ve küçük tam sayılar elenir


def test_key_terms_strip_suffixes_and_stopwords():
    t = key_terms("Fitch'ten Türkiye için 2027 beklentileri")
    assert "fitch" in t and "turki" in t and "icin" not in t and "2027" not in t


def test_overlap():
    a = key_terms("Elektronik ticarette idari para cezaları artırıldı")
    b = key_terms("Perakende ticarette 2027 yılı idari para cezaları %27,83 artırıldı")
    assert overlap(a, b) > 0.6
    assert overlap(a, key_terms("Bitcoin satışı borçluları tehdit ediyor")) == 0
    assert overlap(frozenset(), a) == 0


def test_normalize_title():
    assert normalize_title("Borsa güne yükselişle başladı!") == normalize_title("BORSA GÜNE YÜKSELİŞLE BAŞLADI")
