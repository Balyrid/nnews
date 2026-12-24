"""Stüdyo sayfasının dosyalarını tek klasörde toplar (Pillow ister).

python carousel/studyo/topla.py [ÇIKTI]      varsayılan: data/studyo

Sahneler data/carousel/marka/sahne/*.png'den, logo, yazı tipi ve marka.json depoya girmeyen carousel/marka/ klasöründen alınır.
"""
import json, shutil, sys
from pathlib import Path
from PIL import Image

kok = Path(__file__).resolve().parents[2]; bu = Path(__file__).parent; marka = kok / "carousel/marka"; png = kok / "data/carousel/marka/sahne"
cik = Path(sys.argv[1]) if len(sys.argv) > 1 else kok / "data/studyo"
(cik / "sahne/k").mkdir(parents=True, exist_ok=True); (cik / "yazi").mkdir(exist_ok=True)
for ad in ("index.html", "cizim.js", "kurallar.json"): shutil.copy(bu / ad, cik)
shutil.copy(kok / "data/motor.js", cik)          # npm paketleri: carousel/studyo/motor/derle.sh
for ad in ("logo.png", "marka.json"): shutil.copy(marka / ad, cik)
for f in marka.glob("poppins-*.woff2"): shutil.copy(f, cik / "yazi")
eksik = []
for s in json.loads((bu / "kurallar.json").read_text(encoding="utf-8"))["sahneler"]:
    f, j = png / f"{s['id']}.png", cik / f"sahne/{s['id']}.jpg"
    if not f.exists(): eksik.append(s["id"]); continue
    if j.exists() and j.stat().st_mtime > f.stat().st_mtime: continue
    g = Image.open(f).convert("RGB"); g.save(j, quality=93, subsampling=0); g.resize((176, 220), Image.LANCZOS).save(cik / f"sahne/k/{s['id']}.jpg", quality=84)
print(f"{cik}: {sum(f.stat().st_size for f in cik.rglob('*') if f.is_file()) / 1e6:.1f} MB", "eksik sahne: " + ", ".join(eksik) if eksik else "")
