"""Gerçek embedding modeliyle gruplama regresyon testi (etiketli başlık çiftleri, 16.12.2026 verisi).

Model indirmesi gerektirdiği için varsayılan olarak atlanır:
    RUN_MODEL_TESTS=1 python -m pytest tests/test_clustering_model.py -s
Eşik/ağırlık değiştirdiğinizde çalıştırıp doğruluğun düşmediğini kontrol edin.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.clustering import Cluster, ClusterConfig, Item, similarity
from app.embedding import make_embedder
from app.pipeline import load_clustering_config
from app.textfeat import key_numbers, key_terms

pytestmark = pytest.mark.skipif(os.getenv("RUN_MODEL_TESTS") != "1", reason="RUN_MODEL_TESTS=1 değil")
PAIRS = json.loads((Path(__file__).parent / "fixtures" / "cluster_pairs.json").read_text(encoding="utf-8"))


def test_labeled_pairs():
    cfg = load_clustering_config()
    ccfg = ClusterConfig.from_dict(cfg)
    emb = make_embedder(cfg["embedding"])
    n = int(cfg["embedding"].get("summary_chars", 200))

    def item(d, i):
        text = f"{d['title']}. {d['summary'][:n]}" if d["summary"] else d["title"]
        t = datetime.fromisoformat(d["time"]).replace(tzinfo=timezone.utc)
        return Item(id=str(i), source=d["source"], time=t, vec=emb.embed([text])[0],
                    numbers=frozenset(key_numbers(f"{d['title']} {d['summary']}")), terms=key_terms(d["title"]))

    correct = 0
    for i, p in enumerate(PAIRS):
        c = Cluster(key=1)
        c.add(item(p["a"], i))
        score, parts = similarity(item(p["b"], i), c, ccfg)
        ok = (score >= ccfg.threshold) == p["same_event"]
        correct += ok
        print(f"{'✓' if ok else '✗'} {score:.2f} {'AYNI ' if p['same_event'] else 'FARKL'} {p['b']['title'][:60]}")
    accuracy = correct / len(PAIRS)
    print(f"doğruluk: {accuracy:.0%}")
    # 16.12.2026 ayarlarıyla: %79 (19/24). Bunun altına düşmemeli.
    assert accuracy >= 0.75
