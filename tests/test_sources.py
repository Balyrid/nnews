from app.connectors import REGISTRY
from app.settings import ROOT
from app.sources import load_sources


def test_sources_yaml_is_valid():
    defaults, sources = load_sources(ROOT / "config" / "sources.yaml")
    ids = [s.id for s in sources]
    assert len(ids) == len(set(ids))
    assert all(s.type in REGISTRY for s in sources)
    assert sum(s.enabled for s in sources) >= 5
    assert defaults["interval_minutes"] == 15
