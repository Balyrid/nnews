"""Poppins harflerini 3D yazı için çizgi verisine çevirir: python harf.py poppins-500.woff2 [ext.woff2] > harfler.json (fonttools ve brotli ister)"""
import json, sys
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont

HARF = "ABCÇDEFGĞHIİJKLMNOÖPQRSŞTUÜVWXYZabcçdefgğhıijklmnoöpqrsştuüvwxyz0123456789%$€₺£¥.,+-/&!?:'"
cik = {}
for f in map(TTFont, sys.argv[1:]):
    gs, cm, u = f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm
    for h in HARF:
        if h in cik or ord(h) not in cm: continue
        k = DecomposingRecordingPen(gs); gs[cm[ord(h)]].draw(k); d = []
        for ad, a in k.value:
            n = lambda p: [round(p[0] / u, 3), round(p[1] / u, 3)]
            if ad == "moveTo": d.append(["M", *n(a[0])])
            elif ad == "lineTo": d.append(["L", *n(a[0])])
            elif ad == "curveTo": d.append(["C", *n(a[0]), *n(a[1]), *n(a[2])])
            elif ad == "qCurveTo":
                for i, p in enumerate(a[:-1]): s = a[-1] if i == len(a) - 2 else ((p[0] + a[i + 1][0]) / 2, (p[1] + a[i + 1][1]) / 2); d.append(["Q", *n(p), *n(s)])
        cik[h] = [round(gs[cm[ord(h)]].width / u, 3), d]
json.dump(cik, sys.stdout, ensure_ascii=False, separators=(",", ":")); print("eksik:", [h for h in HARF if h not in cik], file=sys.stderr)
