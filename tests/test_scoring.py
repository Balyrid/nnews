from datetime import datetime, timedelta, timezone

from app.scoring import EventFacts, score_event

NOW = datetime(2026, 12, 16, 8, tzinfo=timezone.utc)
CFG = {"weights": {"kaynak_sayisi": 0.4, "tazelik": 0.2, "google_trends": 0.15, "site_tiklanma": 0.05},
       "params": {"kaynak_sayisi": {"cap": 5}, "tazelik": {"half_life_hours": 8}}}


def facts(n_sources=1, age_h=0.0, extra=None):
    t = NOW - timedelta(hours=age_h)
    return EventFacts(n_sources=n_sources, n_articles=n_sources, first_seen=t, last_seen=t, tickers=[], extra=extra)


def test_more_sources_scores_higher():
    scores = [score_event(facts(n), CFG, NOW)[0] for n in (1, 2, 3, 5, 8)]
    assert scores == sorted(scores) and scores[-1] == scores[-2] == 100.0


def test_freshness_half_life():
    _, b = score_event(facts(5, age_h=8), CFG, NOW)
    assert abs(b["tazelik"]["deger"] - 0.5) < 1e-3


def test_missing_signals_are_renormalized_and_breakdown_sums():
    score, b = score_event(facts(3, age_h=2), CFG, NOW)
    assert set(b) == {"kaynak_sayisi", "tazelik"}
    assert abs(sum(x["agirlik"] for x in b.values()) - 1) < 1e-3
    assert abs(sum(x["katki"] for x in b.values()) - score) < 0.02
    assert 0 <= score <= 100


def test_extra_signal_used_when_present():
    _, b = score_event(facts(1, extra={"google_trends": 0.9}), CFG, NOW)
    assert b["google_trends"]["deger"] == 0.9
    assert abs(sum(x["agirlik"] for x in b.values()) - 1) < 1e-3


def test_empty_weights():
    assert score_event(facts(), {"weights": {}}, NOW) == (0.0, {})
