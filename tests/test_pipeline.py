"""Uçtan uca hat testi: model indirmeden (hashing embedder) gerçek başlık örnekleriyle."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.article import Article
from app.db import ArticleRow, EventRow, KnownTicker, init_db
from app.embedding import HashingEmbedder
from app.pipeline import Pipeline, load_clustering_config
from app.repository import event_detail, save_articles, top_events
from app.scoring import load_scoring_config

NOW = datetime(2026, 12, 16, 9, tzinfo=timezone.utc)


def art(source, title, minutes, summary=""):
    a = Article.build(source=source, url=f"https://{source}.example/{abs(hash(title))}", title=title,
                      summary=summary, published_at=NOW - timedelta(minutes=minutes))
    a.fetched_at = NOW
    return a


ARTICLES = [
    art("ekonomim", "Elektronik ticarette idari para cezaları 2027'de %27,83 artırıldı", 120),
    art("bloomberght", "Elektronik ve perakende ticarette idari para cezaları artırıldı", 100),
    art("cnbce", "Perakende ticarette 2027 yılı idari para cezaları %27,83 artırıldı", 90),
    art("matriks", "Bitcoin 45 bin doların altında, kripto para piyasasında satış baskısı sürüyor", 60),
    art("midas", "Akbank ve Çimsa, COP31'de yeşil finansman iş birliği açıkladı", 30),
    art("matriks", "KAP: [KUVVA ] BORSA İSTANBUL BISTECH DEVRE KESİCİ UYGULAMASI Devre Kesici Uygulaması", 20),
    art("matriks", "KAP: AKBNK [ ] AKBANK T.A.Ş. Özel Durum Açıklaması", 15),
]


@pytest.fixture
def pipeline(tmp_path):
    Session = init_db(f"sqlite:///{tmp_path / 'p.db'}")
    ccfg = load_clustering_config()
    ccfg["threshold"] = 0.55  # hashing embedder kosinüsleri daha düşük
    with Session.begin() as s:
        save_articles(s, ARTICLES)
    return Pipeline(Session, clustering_cfg=ccfg, scoring_cfg=load_scoring_config(), embedder=HashingEmbedder())


def events_by_title(s):
    return {e.title: e for e in s.scalars(select(EventRow))}


def test_end_to_end(pipeline):
    st = pipeline.process(NOW)
    assert st.processed == len(ARTICLES)
    assert st.noise == 1  # devre kesici satırı
    assert "AKBNK" in st.learned_tickers
    with pipeline.Session() as s:
        evs = list(s.scalars(select(EventRow)))
        ceza = [e for e in evs if "ceza" in e.title]
        assert len(ceza) == 1 and ceza[0].n_sources == 3 and ceza[0].n_articles == 3
        assert ceza[0].score == max(e.score for e in evs)
        assert set(ceza[0].score_breakdown) == {"kaynak_sayisi", "tazelik"}
        noise = s.scalar(select(ArticleRow).where(ArticleRow.title.like("%DEVRE KESİCİ%")))
        assert noise.is_noise and noise.event_id is None and noise.tickers == ["KUVVA"]
        cop = s.scalar(select(ArticleRow).where(ArticleRow.title.like("%COP31%")))
        assert sorted(cop.tickers) == ["AKBNK", "CIMSA"]
        assert s.get(KnownTicker, "AKBNK") is not None
        top = top_events(s, limit=1, hours=24 * 3650)  # test verisinin tarihi sabit
        assert top[0].id == ceza[0].id
        ev, arts = event_detail(s, ceza[0].id)
        assert len(arts) == 3


def test_incremental_keeps_event_ids_and_detects_duplicates(pipeline):
    pipeline.process(NOW)
    with pipeline.Session() as s:
        ceza_id = next(e.id for e in s.scalars(select(EventRow)) if "ceza" in e.title)
    later = NOW + timedelta(minutes=30)
    new = [
        art("midas", "Elektronik ticaret ve perakendede idari para cezaları %27,83 arttı", -20),
        # aynı kaynaktan aynı başlık, farklı URL → tekrar
        art("ekonomim", "Elektronik ticarette idari para cezaları 2027'de %27,83 artırıldı!", -25),
    ]
    new[1].url = "https://ekonomim.example/baska-url"
    new[1].id = "dupid0000000000a"
    with pipeline.Session.begin() as s:
        save_articles(s, new)
    st = pipeline.process(later)
    assert st.processed == 2 and st.duplicates == 1
    with pipeline.Session() as s:
        ev = s.get(EventRow, ceza_id)
        assert ev.n_sources == 4 and ev.n_articles == 4  # tekrar sayılmaz
        dup = s.get(ArticleRow, "dupid0000000000a")
        assert dup.duplicate_of and dup.event_id == ceza_id


def test_second_run_is_noop(pipeline):
    pipeline.process(NOW)
    st = pipeline.process(NOW)
    assert st.processed == 0 and st.new_events == 0


def test_recluster_rebuilds(pipeline):
    pipeline.process(NOW)
    st = pipeline.recluster(now=NOW)
    assert st.processed == len(ARTICLES)
    with pipeline.Session() as s:
        assert sum(1 for e in s.scalars(select(EventRow)) if "ceza" in e.title) == 1


def test_split_events_are_merged(tmp_path):
    Session = init_db(f"sqlite:///{tmp_path / 'm.db'}")
    ccfg = load_clustering_config()
    ccfg["threshold"] = 0.99  # gruplamada birleşmesinler…
    ccfg["merge"] = [{"min_centroid": 0.5, "min_lexical": 0.5}]  # …ama birleştirme adımı yakalasın
    with Session.begin() as s:
        save_articles(s, ARTICLES[:3])
    p = Pipeline(Session, clustering_cfg=ccfg, scoring_cfg=load_scoring_config(), embedder=HashingEmbedder())
    st = p.process(NOW)
    assert st.merged >= 1
    with Session() as s:
        evs = list(s.scalars(select(EventRow)))
        assert len(evs) == 1 and evs[0].n_sources == 3
