from datetime import datetime, timedelta, timezone

import numpy as np

from app.clustering import Cluster, ClusterConfig, Item, assign, similarity

T0 = datetime(2026, 12, 16, 7, tzinfo=timezone.utc)


def vec(*xs):
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


def item(id, source, v, hours=0.0, tickers=(), numbers=(), terms=()):
    return Item(id=id, source=source, time=T0 + timedelta(hours=hours), vec=v,
                tickers=frozenset(tickers), numbers=frozenset(numbers), terms=frozenset(terms))


CFG = ClusterConfig(threshold=0.72, shared_ticker=0.08, ticker_conflict=-0.10, shared_number=0.06,
                    grace_hours=6, penalty_per_hour=0.01)


def test_similar_items_join_and_different_split():
    a = item("a", "s1", vec(1, 0, 0))
    b = item("b", "s2", vec(0.95, 0.1, 0), hours=1)
    c = item("c", "s3", vec(0, 1, 0), hours=2)
    clusters = []
    assign([a, b, c], clusters, CFG)
    assert len(clusters) == 2
    assert {i.id for i in clusters[0].items} == {"a", "b"}


def test_items_processed_in_time_order():
    clusters = []
    res = assign([item("late", "s1", vec(1, 0), hours=3), item("early", "s2", vec(1, 0))], clusters, CFG)
    assert [r[0].id for r in res] == ["early", "late"]


def test_shared_ticker_tips_borderline_pair():
    base = vec(1, 0)
    other = vec(0.7, 0.714)  # kosinüs ≈ 0.70: eşiğin altında
    assert len(assign([item("a", "s1", base), item("b", "s2", other)], [], CFG)) == 2
    clusters = []
    assign([item("a", "s1", base, tickers=["THYAO"]), item("b", "s2", other, tickers=["THYAO"])], clusters, CFG)
    assert len(clusters) == 1


def test_ticker_conflict_blocks():
    clusters = []
    assign([item("a", "s1", vec(1, 0), tickers=["THYAO"]),
            item("b", "s2", vec(0.8, 0.6), tickers=["PGSUS"])], clusters, CFG)
    assert len(clusters) == 2


def test_shared_numbers_bonus():
    c = Cluster(key=1)
    c.add(item("a", "s1", vec(1, 0), numbers=["8.1"]))
    s1, p1 = similarity(item("b", "s2", vec(0.7, 0.714), numbers=["8.1"]), c, CFG)
    s0, _ = similarity(item("b", "s2", vec(0.7, 0.714)), c, CFG)
    assert p1["sayi"] == CFG.shared_number and s1 > s0


def test_time_gap_penalty():
    c = Cluster(key=1)
    c.add(item("a", "s1", vec(1, 0)))
    near, _ = similarity(item("b", "s2", vec(1, 0), hours=2), c, CFG)
    far, parts = similarity(item("b", "s2", vec(1, 0), hours=26), c, CFG)
    assert near > far and abs(parts["zaman"] + 0.20) < 1e-6


def test_same_source_and_lexical_parts():
    cfg = ClusterConfig(same_source=-0.03, lexical_weight=0.25, lexical_pivot=0.25)
    c = Cluster(key=1)
    c.add(item("a", "s1", vec(1, 0), terms=["fitch", "turki"]))
    _, p = similarity(item("b", "s1", vec(1, 0), terms=["fitch", "turki"]), c, cfg)
    assert p["ayni_kaynak"] == -0.03 and abs(p["kelime"] - 0.25 * 0.75) < 1e-6
    _, p = similarity(item("b", "s2", vec(1, 0), terms=["bitco"]), c, cfg)
    assert "ayni_kaynak" not in p and p["kelime"] < 0


def test_existing_clusters_are_kept():
    existing = Cluster(key=42)
    existing.add(item("old", "s1", vec(1, 0)))
    clusters = [existing]
    res = assign([item("new", "s2", vec(1, 0), hours=1)], clusters, CFG)
    assert res[0][1].key == 42 and len(clusters) == 1
