"""Bir nesne tarifini (parça listesi, JSON) Blender ile marka sahnesine çevirir. Stüdyo sayfasındaki motor.js aynı tarifi tarayıcıda çizer.

python carousel/tarif.py TARIF.json CIKTI.jpg [genişlik] [örnek sayısı] [en çok bayt]        (bpy ve pillow ister)
Yanına CIKTI.k.jpg adıyla küçük resmini de koyar; atlanan parçaları "HATA: " satırlarıyla bildirir.

Tarif yalnızca veridir: bilinmeyen tür atlanır, sayılar sınırlanır, kod çalıştırılmaz. Alanlar carousel/studyo/kurallar.json içindeki `tasarim`da.
"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from mathutils import Euler, Matrix, Vector
import nesneler as N

ZEMIN = -4.2; hata = []; sayac = [0]
M = {"altin": N.altin, "altin_mat": N.altin_mat, "altin_koyu": N.altin_koyu, "gumus": N.gumus, "siyah": N.lake, "mat_siyah": N.kaucuk, "cam": N.cam,
     "bakir": lambda: N.malzeme("bakir", (.90, .36, .20), .2, 1, doku=3, kabart=.02), "celik": lambda: N.malzeme("celik", (.38, .38, .41), .3, 1, doku=8),
     "beyaz": lambda: N.malzeme("beyaz", (.78, .72, .63), .38, 0, cila=.5), "krem": lambda: N.malzeme("krem", (.62, .48, .32), .6), "amber_cam": lambda: N.malzeme("amber_cam", (1, .5, .12), .02, 0, cam=1., ior=1.4),
     "isik": lambda: N.kor(5), "turkuaz": N.turkuaz, "mercan": N.mercan, "yesil": lambda: N.malzeme("yesil", (.02, .16, .07), .4, 0, cila=.6), "kirmizi": lambda: N.malzeme("kirmizi", (.45, .03, .02), .32, 0, cila=.8),
     "mavi": lambda: N.malzeme("mavi", (.01, .07, .22), .32, 0, cila=.8), "kahve": lambda: N.malzeme("kahve", (.10, .035, .012), .45, 0, cila=.3)}
SIMGE = set("$€₺£¥%₿")

def s(v, on=0., a=-40., b=40.):
    try: v = float(v)
    except (TypeError, ValueError): return on
    return min(b, max(a, v)) if math.isfinite(v) else on

def u3(v, on=0.): return [s(v[i] if i < len(v) else on, on, -360, 360) for i in range(3)] if isinstance(v, list) else [float(v)] * 3 if isinstance(v, (int, float)) else [on] * 3

def noktalar(v, en):
    l = [[s(a) for a in p] for p in (v if isinstance(v, list) else []) if isinstance(p, list) and len(p) >= 2][:en]
    if len(l) < 2: raise ValueError("nokta listesi eksik")
    return l

def cizgi(p):                                                                  # [x,y], [kx,ky,x,y] ya da [k1x,k1y,k2x,k2y,x,y]
    c = [tuple(p[0][-2:])]
    for a in p[1:]:
        x0, y0 = c[-1]
        if len(a) >= 6: c += [tuple((1 - t) ** 3 * q0 + 3 * t * (1 - t) ** 2 * q1 + 3 * t * t * (1 - t) * q2 + t ** 3 * q3 for q0, q1, q2, q3 in ((x0, a[0], a[2], a[4]), (y0, a[1], a[3], a[5]))) for t in (i / 18 for i in range(1, 19))]
        elif len(a) >= 4: c += [tuple((1 - t) ** 2 * q0 + 2 * t * (1 - t) * q1 + t * t * q2 for q0, q1, q2 in ((x0, a[0], a[2]), (y0, a[1], a[3]))) for t in (i / 18 for i in range(1, 19))]
        else: c.append((a[0], a[1]))
    c = [q for i, q in enumerate(c) if not i or math.dist(q, c[i - 1]) > 1e-4]; return c[:-1] if len(c) > 3 and math.dist(c[0], c[-1]) < 1e-3 else c

def agli(o): return N.orgu(o) if o.type != "MESH" else o

def yayli(profil, m, u, n, yay, aci):                                          # tam dönmeyen torna
    v, f, k = [], [], max(3, int(n * yay / 360))
    for r, z in profil: v += [(max(0, r) * math.cos(math.radians(yay) * j / k), max(0, r) * math.sin(math.radians(yay) * j / k), z) for j in range(k + 1)]
    for i in range(len(profil) - 1): f += [(i * (k + 1) + j, i * (k + 1) + j + 1, (i + 1) * (k + 1) + j + 1, (i + 1) * (k + 1) + j) for j in range(k)]
    me = bpy.data.meshes.new("y"); me.from_pydata(v, [], f); me.validate(); me.shade_smooth(); me.set_sharp_from_angle(angle=math.radians(aci)); return N.ekle(me, m, u)

def kutu(k, m, u): b = [max(.01, abs(a)) for a in u3(k.get("boyut"), 1)]; return N.kutu(b, m, u, pah=min(s(k.get("pah"), .04, 0, 5), min(b) * .49))
def silindir(k, m, u):
    r = s(k.get("r"), .5, .005); r2 = r if k.get("r2") is None else s(k["r2"], r, 0); h = s(k.get("h"), 1, .005); p = min(s(k.get("pah"), .03, 0, 2), h * .45, r * .5, r2 * .5 if r2 else 9); b = round(s(k.get("kenar"), 128, 3, 128))
    return N.torna([(0, -h / 2), (r - p, -h / 2)] + ([(r - p * .3, -h / 2 + p * .3), (r, -h / 2 + p)] if p else []) + (([(r2, h / 2 - p), (r2 - p * .3, h / 2 - p * .3)] if p else [(r2, h / 2)]) + [(r2 - p, h / 2)] if r2 else []) + [(0, h / 2)], m, u, b, 20 if b < 20 else 50)
def kure(k, m, u): r = s(k.get("r"), .5, .005); return N.torna([(math.sin(math.pi * i / 48) * r, -math.cos(math.pi * i / 48) * r) for i in range(49)], m, u, 128, 180)
def halka(k, m, u):
    R, r = s(k.get("R"), 1, .01), s(k.get("r"), .1, .003); return yayli([(R + r * math.cos(2 * math.pi * i / 28), r * math.sin(2 * math.pi * i / 28)) for i in range(29)], m, u, 128, s(k.get("yay"), 360, 5, 360), 180)
def torna(k, m, u): return yayli([p[:2] for p in noktalar(k.get("profil"), 80)], m, u, round(s(k.get("kenar"), 128, 3, 200)), s(k.get("yay"), 360, 5, 360), s(k.get("keskin"), 30, 1, 180))
def tup(k, m, u):
    p = [(a + [0, 0])[:3] for a in noktalar(k.get("noktalar"), 60)]; r = s(k.get("r"), .05, .002, 5); c = [Vector(a) for a in p] if k.get("koseli") else N.pruzsuz(p, 10); o = agli(N.tup(c, r, m, u))
    for q in (c[0], c[-1]): N.torna([(math.sin(math.pi * i / 16) * r, -math.cos(math.pi * i / 16) * r) for i in range(17)], m, u, 32, 180, yer=q)
    return o
def kalip(k, m, u):
    d, p = s(k.get("kalinlik"), .3, .005), s(k.get("pah"), .03, 0, 2); p = min(p, d * .45); c = bpy.data.curves.new("k", "CURVE"); c.dimensions = "2D"; c.fill_mode = "BOTH"; c.extrude = d / 2 - p; c.bevel_depth = p; c.offset = -p; c.bevel_resolution = 4; yollar = [cizgi(noktalar(k.get("sekil"), 120))]
    for a in (k.get("delikler") if isinstance(k.get("delikler"), list) else [])[:24]:
        yollar.append([(s(a.get("x")) + s(a.get("r"), .1, .01) * math.cos(math.pi * i / 32), s(a.get("y")) + s(a.get("r"), .1, .01) * math.sin(math.pi * i / 32)) for i in range(64)] if isinstance(a, dict) else cizgi(noktalar(a, 80)))
    for y in yollar:
        q = c.splines.new("POLY"); q.points.add(len(y) - 1); q.use_cyclic_u = True
        for a, b in zip(q.points, y): a.co = (*b[:2], 0, 1)
    return N.orgu(N.ekle(c, m, u))
def yazi(k, m, u): return agli(N.yazi("".join(h for h in str(k.get("metin", "₺"))[:14] if h.isprintable()), s(k.get("boy"), 1, .05) * 1.0, s(k.get("derin"), .08, .005) / 2, m, u, pah=min(.012, s(k.get("boy"), 1, .05) * .01)))
def para(k, m, u): return N.para(u, r=s(k.get("r"), .6, .05), k=s(k.get("h"), .13, .01), simge=k.get("simge") if k.get("simge") in SIMGE else None, m=m)
def deste(k, m, u): r = s(k.get("r"), .6, .05); return N.deste(0, 0, round(s(k.get("adet"), 5, 1, 24)), r, r * .21, 0, k.get("simge") if k.get("simge") in SIMGE else None, u)
BICIM = {"kutu": kutu, "silindir": silindir, "kure": kure, "halka": halka, "torna": torna, "tup": tup, "kalip": kalip, "yazi": yazi, "para": para, "deste": deste}

def kur(liste, ust, derin=0):
    for k in (liste if isinstance(liste, list) else [])[:80]:
        if not isinstance(k, dict) or derin > 4: continue
        t = k.get("tekrar") if isinstance(k.get("tekrar"), dict) else None; n = round(s(t.get("adet"), 1, 1, 60)) if t else 1
        for i in range(n):
            sayac[0] += 1
            if sayac[0] > 600: return
            w = N.bos(ust=ust)
            if t and t.get("cember"): w.rotation_euler.z = i / n * 2 * math.pi
            elif t: w.location = [a * i for a in u3(t.get("kay"))]; w.rotation_euler = [N.R(a * i) for a in u3(t.get("don"))]
            b = N.bos(u3(k.get("yer")), u3(k.get("don")), ust=w); b.scale = [min(20, max(.01, abs(a) or 1)) for a in u3(k.get("olcek"), 1)]
            try:
                if k.get("tur") == "grup": kur(k.get("parcalar"), b, derin + 1)
                elif k.get("tur") in BICIM: BICIM[k["tur"]](k, M.get(k.get("malzeme"), N.altin)(), b)
                else: hata.append(f"bilinmeyen tür: {str(k.get('tur'))[:20]}"); break
            except Exception as e: hata.append(f"{k.get('tur')}: {e}"); break

def mum_tohumu(t, egim):                                                       # karede görünen kısmının (4-20. mumlar) yönü istenen süs grafiğini veren tohum
    def yol(t):
        r = N.random.Random(t); y, c = 0., [0.]
        for _ in range(24): y += r.gauss(egim / 24, .42); r.uniform(.15, .6); r.uniform(-.1, .1); c.append(y)
        return c
    return min(range(t, t + 400), key=lambda t: (lambda c: abs(c[20] - c[4] - egim * .8) + abs(c[12] - c[4] - egim * .4) * .5 + abs(c[12] - egim / 2) + max(0, max(c[3:22]) - c[12] - abs(egim) * .4 - .5) * 3)(yol(t)))

def ciz(tarif, cikti, w=1200, ornek=64):
    """Tarifi çizip hata listesini döndürür. Nesne, yazının altındaki alana sığacak biçimde ölçeklenir."""
    hata.clear(); sayac[0] = 0; N.dunya(); sc = bpy.context.scene
    havada = bool(tarif.get("havada")); N.studyo(1.1, on=.7); havada or N.zemin(ZEMIN)
    N.kamera(.08, odak=(.3, -1, -2), yukseklik=s(tarif.get("bakis"), 7, 2, 24), kayma=-.07); kam = sc.camera
    dis = N.bos(); don = N.bos(don=(0, 0, s(tarif.get("don"), 20, -180, 180)), ust=dis); once = set(sc.objects); kur(tarif.get("parcalar"), don); bpy.context.view_layer.update()
    p = [o.matrix_world @ v.co for o in sc.objects if o not in once and o.type == "MESH" for v in list(o.data.vertices)[::max(1, len(o.data.vertices) // 400)]]
    if not p: raise ValueError("tarifte çizilebilir parça yok: " + "; ".join(hata[:3]))
    a, b = Vector(map(min, zip(*p))), Vector(map(max, zip(*p))); orta = (a + b) / 2; taban = Vector((orta.x, orta.y, orta.z if havada else a.z)); yer = Vector((s(tarif.get("kaydir"), .35, -1.5, 1.5), .3, -1.7 if havada else ZEMIN))
    G = kam.matrix_world.inverted()
    def sinir(k):
        x, y = [], []
        for q in p: c = G @ ((q - taban) * k + yer); x.append(.5 + c.x / -c.z * 28 / 8); y.append(.5 - .07 - c.y / -c.z * 28 / 10)
        return min(x), max(x), min(y), max(y)
    az, cok = .001, 60.
    for _ in range(26):
        k = math.sqrt(az * cok); x0, x1, y0, y1 = sinir(k)
        if x1 - x0 < .80 and y0 > .425 and y1 < .90: az = k
        else: cok = k
    k = az; x0, x1, _, _ = sinir(k); para = not havada and tarif.get("paralar") is not False
    if para and x1 - x0 < .56: yer.x += min(1.1, (.92 - x1) * 8); x0, x1, _, _ = sinir(k)                      # dar nesne sağa, para destesi sola
    yer.x -= max(0, x1 - .93) * 8; yer.x += max(0, .08 - x0) * 8; dis.scale = (k,) * 3; dis.location = yer - taban * k; x0, x1, _, _ = sinir(k)
    if para:
        for x, y, n in ((-2.6, .6, 6), (-1.5, -1.1, 3)) if x0 > .4 else ((-2.75, .4, 5),) if x0 > .32 else ((3, .8, 5),) if x1 < .66 else (): N.deste(x, y, n, .72, .15, ZEMIN, tarif.get("paralar") if tarif.get("paralar") in SIMGE else "₺")
    egim = {"yukselis": 1.7, "dusus": -1.7, "yatay": 0.}.get(tarif.get("mumlar")); tohum = sum(map(ord, str(tarif.get("ad", "")))) % 97 + 3
    if egim is not None: N.mumlar(N.bos((0, 16, -3.95 - egim * .75), olcek=1.5), mum_tohumu(tohum, egim), 24, .52, egim / 24, 1.1)
    N.arka(tohum); kam.data.dof.focus_distance = -(G @ Vector((yer.x, yer.y - (b - a).y * .22 * k, -2))).z
    N.fon({"orta": N.FON["1"], "sag": N.FON["2"], "sag_alt": N.FON["3"], "cift": N.FON["4"]}.get(tarif.get("fon"), N.FON["1"])); N.goruntule(cikti, w, ornek); return hata

def kaydet(png, cikti, enfazla):
    from PIL import Image
    g = Image.open(png).convert("RGB"); g.resize((176, 220), Image.LANCZOS).save(cikti[:-4] + ".k.jpg", quality=84)
    for q in range(92, 40, -4):
        g.save(cikti, quality=q, optimize=True)
        if os.path.getsize(cikti) <= enfazla: break

if __name__ == "__main__":
    a = sys.argv[1:]; w, n, b = [int(x) for x in a[2:5]] + [1200, 64, 10 ** 9][len(a[2:5]):]; png = a[1] + ".png"
    for h in ciz(json.load(open(a[0], encoding="utf-8")), png, w, n): print("HATA:", h)
    kaydet(png, a[1], b); os.remove(png)
