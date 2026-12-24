"""Artifact sürümü: kalıcı durum, sayfa belgeleri, yazma çağrıları."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.artifact import __main__ as job
from app.artifact import carousel, export, state
from app.db import ArticleRow, EventRow, init_db

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)  # 09:00 İstanbul


def article(i, event_id, hours_ago=1.0, **kw):
    t = NOW - timedelta(hours=hours_ago)
    return ArticleRow(id=f"a{i}", source=kw.pop("source", "matriks"), url=f"https://ornek.test/{i}", title=f"Haber {i}",
                      summary="Giriş", published_at=t, fetched_at=t, tickers=[], raw_categories=[], processed_at=t,
                      event_id=event_id, **kw)


def event(i, hours_ago=1.0, tickers=(), score=50.0):
    t = NOW - timedelta(hours=hours_ago)
    return EventRow(id=i, title=f"Olay {i}", first_seen=t, last_seen=t, created_at=t, updated_at=t, n_articles=1,
                    n_sources=1, sources=["matriks"], tickers=list(tickers), score=score,
                    score_breakdown={"tazelik": {"ham": 1.0, "deger": 0.9, "agirlik": 1.0, "katki": 50.0}})


def db(path, *rows):
    Session = init_db(f"sqlite:///{path}")
    with Session.begin() as s:
        s.add_all(rows)
    return Session


def test_state_roundtrip_keeps_ids_and_counter(tmp_path):
    Session = db(tmp_path / "a.db", event(7), event(9), article(1, 7), article(2, 9), event(3, 60), article(3, 3, 90))
    with Session.begin() as s:
        s.delete(s.get(EventRow, 9))           # en yüksek numara silinse de yeniden verilmemeli
    docs = state.dump(tmp_path / "a.db", NOW)
    state.restore(json.loads(json.dumps(docs)), tmp_path / "b.db")
    Session = init_db(f"sqlite:///{tmp_path / 'b.db'}")
    with Session.begin() as s:
        assert [e.id for e in s.query(EventRow)] == [7]                 # 48 saatten eski olay taşınmaz
        assert {a.id for a in s.query(ArticleRow)} == {"a1", "a2"}
        new = event(None)
        s.add(new)
        s.flush()
        assert new.id == 10


def test_state_refuses_missing_or_mixed_parts(tmp_path, monkeypatch):
    db(tmp_path / "a.db", event(1), article(1, 1))
    monkeypatch.setattr(state, "PART_CHARS", 200)
    docs = state.dump(tmp_path / "a.db", NOW)
    assert docs["meta"]["parts"] > 2
    for broken in ({k: v for k, v in docs.items() if k != "p1"}, {**docs, "p1": docs["p0"]}, {}):
        with pytest.raises(state.StateError):
            state.restore(broken, tmp_path / "b.db")
    assert not (tmp_path / "b.db").exists()


def test_shards_keep_old_events_and_redirect_merged(tmp_path):
    Session = db(tmp_path / "a.db", event(101), article(1, 101), article(2, 101))
    old = {"b1": {"events": {
        "150": {"id": 150, "last_seen": export.iso(NOW - timedelta(hours=3)), "articles": [{"url": "https://ornek.test/2"}]},
        "120": {"id": 120, "last_seen": export.iso(NOW - timedelta(days=5)), "articles": []}}}}
    with Session() as s:
        shards = export.event_shards(s, old, {"matriks": "Matriks"}, NOW)
    events = shards["b1"]["events"]
    assert events["150"] == {"m": 101}         # birleşen olay yeni kimliğe gider
    assert events["120"]["id"] == 120          # durumdan düşmüş eski olay korunur
    assert events["101"]["articles"][0]["source_name"] == "Matriks"
    assert shards["b1"]["last"] == export.iso(NOW - timedelta(hours=1))


def test_index_carries_history_and_drops_stale_rows(tmp_path):
    Session = db(tmp_path / "a.db", event(101, tickers=["THYAO"]), article(1, 101))
    row = lambda i, h: {"id": i, "title": "x", "score": 1, "n_sources": 1, "last_seen": export.iso(NOW - timedelta(hours=h))}  # noqa: E731
    old = {"tickers": {"THYAO": {"events": [row(150, 3), row(90, 100), row(5, 24 * 40)], "reports": []}},
           "reports": [{"date": "2026-12-22", "llm": True, "count": 12}], "shards": {"b0": "2026-12-19T00:00+03:00"}}
    rep = {"date": "2026-12-23", "generator": {"llm": True},
           "items": [{"rank": 1, "title": "Başlık", "why": "Neden", "tickers": ["THYAO"]}]}
    with Session() as s:
        idx = export.index_doc(s, old, {"b1": {"last": "z"}}, [rep], NOW)
    assert [e["id"] for e in idx["tickers"]["THYAO"]["events"]] == [101, 90]
    assert idx["tickers"]["THYAO"]["reports"] == [{"date": "2026-12-23", "rank": 1, "title": "Başlık", "why": "Neden"}]
    assert [r["date"] for r in idx["reports"]] == ["2026-12-23", "2026-12-22"]
    assert idx["shards"] == {"b0": "2026-12-19T00:00+03:00", "b1": "z"}


def test_field_covers_yesterday_in_columns(tmp_path):
    # NOW 23 Aralık 09:00 İst.: dün 00:00'dan (33 saat önce) eskisi girmez
    Session = db(tmp_path / "a.db", event(1, 1, score=20), event(2, 32, score=70), event(3, 34, score=90))
    with Session() as s:
        f = export.field_doc(s, NOW)
    assert (f["total"], f["id"], f["score"], f["at"]) == (2, [2, 1], [70, 20], [60, 480])
    assert f["title"] == ["Olay 2", "Olay 1"]


def test_report_due_once_a_day():
    cfg = {"schedule": "08:00"}
    at = lambda h, m: datetime(2026, 12, 23, h - 3, m, tzinfo=timezone.utc)  # noqa: E731
    assert not job.report_due({}, at(7, 20), cfg)
    assert job.report_due({}, at(7, 53), cfg)
    assert job.report_due({"reports": [{"date": "2026-12-22"}]}, at(11, 53), cfg)       # kaçan rapor sonra yazılır
    assert not job.report_due({"reports": [{"date": "2026-12-23"}]}, at(11, 53), cfg)


def test_batches_state_first_live_last_only_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "WORK", tmp_path)
    monkeypatch.setattr(job, "CALL_BYTES", 300)
    base = {"state": {"p0": {"version": 4, "data": None}}, "events": {"b0": {"version": 2, "data": {"x": 1}}},
            "radar": {"live": {"version": 9, "data": {}}}}
    calls = job.write_batches(base, {"state/p0": {"d": "1"}, "state/meta": {"parts": 1}, "events/b0": {"x": 1},
                                     "events/b1": {"x": "y" * 250}, "radar/index": {"i": "z" * 100},
                                     "radar/live": {"updatedAt": "t"}})
    assert [[f["path"] for f in c] for c in calls] == [
        ["state/p0", "state/meta"], ["events/b1"], ["radar/index", "radar/live"]]   # değişmeyen b0 yazılmaz
    assert calls[0][0]["ifVersion"] == 4 and "ifVersion" not in calls[0][1] and calls[-1][-1]["ifVersion"] == 9
    with pytest.raises(state.StateError):        # durum iki çağrıya bölünemez
        job.write_batches(base, {"state/p0": {"d": "1" * 200}, "state/p1": {"d": "1" * 200}})


def line(id_, data, version=1):
    return json.dumps({"notice": "veri", "id": id_, "data": data, "version": version})


def fake_run(monkeypatch, tmp_path, ok=True):
    """Ağ yerine sabit iki olay koyan toplama."""
    monkeypatch.setattr(job, "WORK", tmp_path / "is")

    def collect(Session, _now):
        now = datetime.now(timezone.utc)
        with Session.begin() as s:
            if not s.get(EventRow, 1):
                for i in (1, 2):
                    e, a = event(i, tickers=["THYAO"]), article(i, i)
                    e.first_seen = e.last_seen = a.published_at = a.fetched_at = now - timedelta(hours=1)
                    s.add_all([e, a])
        return ok

    monkeypatch.setattr(job, "collect", collect)


def outputs(tmp_path):
    out = {}
    for f in (tmp_path / "is" / "yaz").glob("*.json"):
        col, key = f.stem.split("_", 1)
        out[f"{col}/{key}"] = json.loads(f.read_text(encoding="utf-8"))
    return out


def test_first_run_then_restored_run(tmp_path, monkeypatch, capsys):
    fake_run(monkeypatch, tmp_path)
    monkeypatch.setattr(job, "report_due", lambda *_: False)
    assert job.main(["calistir"]) == 3 and "Hiçbir şey yazma" in capsys.readouterr().err   # durum yok, --ilk yok
    assert job.main(["calistir", "--ilk"]) == 0
    first = outputs(tmp_path)
    assert {"state/p0", "state/meta", "events/b0", "radar/index", "radar/field", "radar/status", "radar/live"} <= set(first)
    first["radar/live"]["updatedAt"] = "eski"
    f = tmp_path / "belgeler.txt"
    f.write_text("\n".join(line(k.split("/")[1], d, 3) for k, d in first.items()), encoding="utf-8")
    capsys.readouterr()
    assert job.main(["calistir", str(f)]) == 0
    calls = [json.loads(x.split(": ", 1)[1]) for x in capsys.readouterr().out.splitlines() if x.startswith("ÇAĞRI")]
    assert all(i["ifVersion"] == 3 for c in calls for i in c)
    assert calls[0][-1]["path"] == "state/meta" and calls[-1][-1]["path"] == "radar/live"


def test_failed_collection_does_not_look_fresh(tmp_path, monkeypatch):
    fake_run(monkeypatch, tmp_path, ok=False)
    assert job.main(["calistir", "--ilk"]) == 0
    assert set(outputs(tmp_path)) == {"state/p0", "state/meta", "radar/status"}


def test_report_round(tmp_path, monkeypatch, capsys):
    fake_run(monkeypatch, tmp_path)
    monkeypatch.setattr(job, "report_due", lambda *_: True)
    monkeypatch.setattr("app.report.builder.report_window",
                        lambda day, cfg, now=None: (now - timedelta(hours=24), now))
    assert job.main(["calistir", "--ilk"]) == 0
    assert "RAPOR GEREKLİ" in capsys.readouterr().out and not (tmp_path / "is" / "yaz").exists()
    girdi = (tmp_path / "is" / "rapor_girdisi.md").read_text(encoding="utf-8")
    assert "Haber 1" in girdi and "talimat" in girdi
    answer = tmp_path / "is" / "rapor.json"
    answer.write_text('{"gunun_ozeti": "x", "olaylar": [{"olay_idleri": ["1"]}]}', encoding="utf-8")
    assert job.main(["rapor"]) == 2
    answer.write_text(json.dumps({"gunun_ozeti": "Özet", "olaylar": [
        {"olay_idleri": [1, 999], "baslik": "Yeni başlık", "ozet": "Ö", "neden_onemli": "N", "hisseler": ["THYAO", "SAHTE"]}]}),
        encoding="utf-8")
    assert job.main(["rapor"]) == 0
    docs = outputs(tmp_path)
    rep = next(d for k, d in docs.items() if k.startswith("reports/"))
    assert rep["summary"] == "Özet" and rep["generator"] == {"llm": True}
    assert rep["items"][0]["event_ids"] == [1] and rep["items"][0]["tickers"] == ["THYAO"]
    assert len(rep["items"]) == 2                                     # atlanan olay kaynak başlığıyla eklenir
    assert docs["radar/index"]["reports"][0]["llm"] is True


def test_collect_survives_processing_failure(tmp_path, monkeypatch, capsys):
    Session = db(tmp_path / "a.db")
    result = SimpleNamespace(source_id="m", ok=True, fetched=1, new=1, error=None)
    monkeypatch.setattr(job, "collect_all", lambda *a: [result])
    monkeypatch.setattr("app.signals.refresh.SignalRefresher.run", lambda self, now=None: SimpleNamespace(errors=[]))

    def boom(self, now=None):
        raise OSError("model indirilemedi")

    monkeypatch.setattr("app.pipeline.Pipeline.process", boom)
    assert job.collect(Session, NOW) is False and "İŞLEME HATASI" in capsys.readouterr().out


# ---------------------------------------------------------------- Carousel Stüdyosu

NEWS = [{"ad": "Matriks", "baslik": "Benzine 2,30 TL zam", "ozet": "İstanbul'da litre 77,40 TL, ons 3.575 dolar.", "url": "https://ornek.test",
         "zaman": "2026-12-23T08:00+03:00"}]


def draft(olay_id=1, metin="Litre fiyatı\n77,40 TL oldu.", **kw):
    return {"olay_id": olay_id, "baslik": "Benzin zammı", "aciklama": "Benzine 2,3 TL zam geldi.", "etiketler": ["Benzin"],
            "kareler": [{"sahne": "benzin1", "dev": "BENZİN", "sira": ["Zam", "Pompa", "Litre"], "ara": ["Fiyat", "2,30 TL arttı."]},
                        {"sahne": "benzin2", "baslik": "Yeni fiyat", "metin": metin},
                        {"sahne": "benzin4", "baslik": "Neden önemli?", "metin": "23 Aralık 2026 itibarıyla."}], **kw}


def test_carousel_numbers_must_come_from_the_news():
    rules = carousel.load_rules()
    assert set(carousel.numbers("3.575 ve 2,30, yüzde 87'ye 24.12.2026 1.234,50")) == {"3575", "2.3", "87", "24", "12", "2026", "1234.5"}
    assert carousel.problems(draft(), NEWS, rules) == []
    assert carousel.problems(draft(metin="50 litrede 115 TL"), NEWS, rules) == ["kaynakta geçmeyen sayılar: 50, 115"]


def test_carousel_rejects_bad_shape():
    rules = carousel.load_rules()
    d = draft(metin="a\nb\nc\nd\ne")
    d["kareler"][2]["sahne"] = "benzin1"
    assert len(carousel.problems(d, NEWS, rules)) == 2
    for bad in ({}, {"kareler": ["x"] * 3}, {"kareler": [{}, {}, {}]}):
        assert carousel.problems(bad, NEWS, rules)
    adaylar = [{"id": 1, "haberler": NEWS}]
    good, err = carousel.check([draft(), draft(9), draft()], adaylar, rules)
    assert [g["olay_id"] for g in good] == [1] and len(err) == 2
    assert carousel.check({"x": 1}, adaylar, rules)[0] == []


def check_images(work, monkeypatch, capsys, path):
    """Tarif → önizleme → son çizim → yüklenen dosyanın kimliğiyle belgeler; Blender yerine sahte çizim."""
    def blender(cmd, **_):
        out = Path(cmd[3])
        out.write_bytes(b"jpg"), out.with_suffix(".k.jpg").write_bytes(b"k")
        return SimpleNamespace(stdout="HATA: parça 3 çizilemedi\nbitti\n", stderr="", returncode=0)

    monkeypatch.setattr(job.gorsel.subprocess, "run", blender)
    assert "1.json" in (work / "gorsel_girdisi.md").read_text(encoding="utf-8")
    recipe = work / "gorsel" / "1.json"
    recipe.write_text('{"ad": "pompa"}', encoding="utf-8")               # eksik tarif çizilmez, taslak hazır sahneyle kalır
    assert job.main(["gorsel", "--son"]) == 0
    out = capsys.readouterr().out
    assert "GÖRSEL ATLANDI 1" in out and "GÖRSEL YÜKLE" not in out
    recipe.write_text('{"ad": "pompa", "parcalar": [{"tur": "kure"}]}', encoding="utf-8")
    assert job.main(["gorsel"]) == 0 and "parça 3 çizilemedi" in capsys.readouterr().out
    assert job.main(["gorsel", "--son"]) == 0
    files = json.loads(capsys.readouterr().out.split("GÖRSEL YÜKLE: ")[1].splitlines()[0])
    assert [f["name"] for f in files] == ["1.jpg"]
    assert job.main(["gorsel", "--kimlik", "1=../kotu"]) == 2
    capsys.readouterr()
    assert job.main(["gorsel", "--kimlik", "1=" + "a" * 32]) == 0
    call = json.loads(capsys.readouterr().out.split("STÜDYO ÇAĞRISI: ")[1])
    key = "g-" + path.split("/")[1]
    assert [(c["path"], c.get("ifVersion")) for c in call] == [(f"nesne/{key}", None), (path, 1)]
    obj, new = (json.loads(Path(c["file_path"]).read_text(encoding="utf-8")) for c in call)
    assert obj["gorsel"] == "a" * 32 and json.loads(obj["tarif"])["ad"] == "pompa"
    assert new["kareler"][0]["sahne"] == key and new["kareler"][0]["dev"] == "BENZİN" and len(new["kareler"]) == 3


def test_studio_once_a_day_and_after_radar(tmp_path, monkeypatch, capsys):
    fake_run(monkeypatch, tmp_path)
    monkeypatch.setattr(job, "report_due", lambda *_: False)
    monkeypatch.setattr(carousel, "START", (0, 0))
    monkeypatch.setattr(carousel, "MIN_SOURCES", 1)
    assert job.main(["calistir", "--ilk"]) == 0
    assert "STÜDYO" not in capsys.readouterr().out                      # stüdyo belgesi verilmediyse dokunulmaz
    docs = outputs(tmp_path)

    def again(gundem):
        f = tmp_path / "b.txt"
        f.write_text("\n".join([*(line(k.split("/")[1], d, 3) for k, d in docs.items()), line("bugun", gundem, 7)]), encoding="utf-8")
        assert job.main(["calistir", str(f)]) == 0
        return capsys.readouterr().out

    out = again({})
    assert out.index("ÇAĞRI 1") < out.index("CAROUSEL GEREKLİ") and "STÜDYO ÇAĞRISI" not in out
    assert "Haber 1" in (tmp_path / "is" / "carousel_girdisi.md").read_text(encoding="utf-8")
    answer = tmp_path / "is" / "carousel.json"
    ok, bad = draft(1, "Yeni fiyat belli oldu."), draft(2)
    ok["kareler"][0]["ara"][1], ok["kareler"][2]["metin"], ok["aciklama"] = "zam geldi.", "Pompaya yansır.", "Zam geldi."
    answer.write_text(json.dumps([ok, bad]), encoding="utf-8")
    assert job.main(["carousel"]) == 2 and "77,40" in capsys.readouterr().err
    assert job.main(["carousel", "--eksik"]) == 0
    call = json.loads(capsys.readouterr().out.split("STÜDYO ÇAĞRISI: ")[1].splitlines()[0])
    assert [c["path"].split("/")[0] for c in call] == ["taslak", "gundem"] and "ifVersion" not in call[0] and call[1]["ifVersion"] == 7
    gundem = json.loads(open(call[1]["file_path"], encoding="utf-8").read())
    assert gundem["yapilan"] == [1] and len(gundem["olaylar"]) == 2
    check_images(tmp_path / "is", monkeypatch, capsys, call[0]["path"])
    out = again(gundem)                                                  # aynı gün ikinci kez taslak istenmez
    assert "CAROUSEL GEREKLİ" not in out and "STÜDYO ÇAĞRISI" in out
    monkeypatch.setattr(carousel, "gundem", lambda *_: 1 / 0)            # stüdyo hatası radarı durdurmaz
    out = again(gundem)
    assert "ÇAĞRI 1" in out and "STÜDYO ATLANDI" in out
