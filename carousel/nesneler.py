"""Carousel için gerçekçi 3D nesneler ve sahneler (Blender Cycles, ekransız çalışır).

python nesneler.py SAHNE CIKTI.png [genişlik] [örnek sayısı]

Kare düzlemi 8×10 birimdir: x -4..4, z -5..5; y derinliktir ve + yönü izleyiciden uzağa gider.
Yazı üstte durduğu için nesneler z < 1 bölgesinde kalır. Arkadaki amber ışık geçişi de sahnenin parçasıdır; yazı ve logoyu marka.html ekler.
"""
import math, os, random, sys
import bpy
from mathutils import Euler, Vector

YAZI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marka", "poppins-latin{}-{}-normal.woff2")
R = math.radians


# ------------------------------------------------------------------ malzeme
def malzeme(ad, renk, puruz=.2, metal=0., **k):
    if ad in bpy.data.materials: return bpy.data.materials[ad]
    m = bpy.data.materials.new(ad); m.use_nodes = True; n = m.node_tree; p = n.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*renk, 1); p.inputs["Roughness"].default_value = puruz; p.inputs["Metallic"].default_value = metal
    for a, v in {"cam": "Transmission Weight", "cila": "Coat Weight", "ior": "IOR", "isik": "Emission Strength", "fircali": "Anisotropic"}.items():
        if a in k: p.inputs[v].default_value = k[a]
    if "isik" in k: p.inputs["Emission Color"].default_value = (*renk, 1)
    if k.get("doku"):                                              # çok hafif yüzey kusuru: metal plastik gibi durmasın
        t = n.nodes.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = k["doku"]; t.inputs["Detail"].default_value = 6
        c = n.nodes.new("ShaderNodeTexCoord"); h = n.nodes.new("ShaderNodeMapping"); h.inputs["Scale"].default_value = k.get("yon", (1, 1, 1))
        r = n.nodes.new("ShaderNodeMapRange"); r.inputs["To Min"].default_value = puruz * .75; r.inputs["To Max"].default_value = puruz * 1.45
        b = n.nodes.new("ShaderNodeBump"); b.inputs["Strength"].default_value = k.get("kabart", .03); b.inputs["Distance"].default_value = .02
        L = n.links.new; L(c.outputs["Object"], h.inputs["Vector"]); L(h.outputs["Vector"], t.inputs["Vector"]); L(t.outputs[0], r.inputs["Value"]); L(r.outputs[0], p.inputs["Roughness"]); L(t.outputs[0], b.inputs["Height"]); L(b.outputs[0], p.inputs["Normal"])
    return m

altin = lambda: malzeme("altin", (.95, .59, .33), .17, 1, doku=3, kabart=.02)
altin_mat = lambda: malzeme("altin_mat", (.93, .58, .34), .3, 1, doku=26, yon=(1, 1, 14), kabart=.05)
altin_koyu = lambda: malzeme("altin_koyu", (.42, .23, .08), .3, 1, doku=8)
lake = lambda: malzeme("lake", (.006, .005, .005), .22, 0, cila=1., doku=5, kabart=.01)
kaucuk = lambda: malzeme("kaucuk", (.012, .010, .009), .5, 0, doku=60, kabart=.12)
cam = lambda: malzeme("cam", (1, 1, 1), 0, 0, cam=1., ior=1.46)
yakit = lambda: malzeme("yakit", (1, .50, .10), .0, 0, cam=1., ior=1.33, isik=.10)
mercek = lambda: malzeme("mercek", (1, 1, 1), 0, 0, cam=1., ior=1.05)
kum = lambda: malzeme("kum", (.95, .44, .11), .7, .35, doku=70, kabart=.9, isik=.30)
turkuaz = lambda g=1.6: malzeme(f"turkuaz{g}", (.02, .62, .68), .4, 0, isik=g)
mercan = lambda g=1.6: malzeme(f"mercan{g}", (.95, .19, .12), .4, 0, isik=g)
kor = lambda g=6.: malzeme(f"kor{g}", (1, .42, .09), .4, 0, isik=g)


# ------------------------------------------------------------------ geometri
def ekle(veri, m, ust=None, ad="n"):
    o = bpy.data.objects.new(ad, veri); bpy.context.scene.collection.objects.link(o); veri.materials.append(m)
    if ust: o.parent = ust
    return o

def bos(yer=(0, 0, 0), don=(0, 0, 0), olcek=1., ust=None):
    e = bpy.data.objects.new("b", None); bpy.context.scene.collection.objects.link(e); e.location = yer; e.rotation_euler = [R(a) for a in don]; e.scale = (olcek,) * 3; e.parent = ust
    return e

def orgu(o, aci=32):                                               # eğriyi ağa çevir, keskin kenarları koru
    bpy.context.view_layer.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.shade_smooth(); me.set_sharp_from_angle(angle=R(aci)); y = bpy.data.objects.new(o.name, me); bpy.context.scene.collection.objects.link(y); y.parent = o.parent; y.matrix_local = o.matrix_local.copy()
    bpy.data.objects.remove(o); return y

def yol(*adim, n=18):
    p = []
    for a in adim:
        if len(a) == 2: p.append(a)
        else:
            (cx, cy, x, y), (x0, y0) = a, p[-1]
            for i in range(1, n + 1): t = i / n; p.append(((1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x, (1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y))
    return p

def kalip(p, derin, pah, m, ust, z=0.):                            # xy düzleminde kapalı şekil, z boyunca kalınlık
    c = bpy.data.curves.new("k", "CURVE"); c.dimensions = "2D"; c.fill_mode = "BOTH"; c.extrude = derin / 2; c.bevel_depth = pah; c.bevel_resolution = 6
    s = c.splines.new("POLY"); s.points.add(len(p) - 1); s.use_cyclic_u = True
    for q, a in zip(s.points, p): q.co = (*a, 0, 1)
    o = ekle(c, m, ust); o.location.z = z; return orgu(o)

def pruzsuz(p, n=16):                                              # noktalardan geçen Catmull-Rom
    p = [Vector(a) for a in p]; p = [p[0] * 2 - p[1]] + p + [p[-1] * 2 - p[-2]]; c = []
    for i in range(1, len(p) - 2):
        a, b, d, e = p[i - 1:i + 3]
        for k in range(n): t = k / n; c.append(.5 * (2 * b + (d - a) * t + (2 * a - 5 * b + 4 * d - e) * t * t + (3 * b - a - 3 * d + e) * t ** 3))
    return c + [p[-2]]

def tup(p, r, m, ust=None, kalin=None, kenar=10):
    c = bpy.data.curves.new("t", "CURVE"); c.dimensions = "3D"; c.bevel_depth = r; c.bevel_resolution = kenar; c.use_fill_caps = True
    s = c.splines.new("POLY"); s.points.add(len(p) - 1); s.use_smooth = True
    for i, (q, a) in enumerate(zip(s.points, p)): q.co = (*a, 1); q.radius = kalin(i / (len(p) - 1)) if kalin else 1
    return ekle(c, m, ust)

def torna(profil, m, ust=None, n=160, aci=30, dalga=None, yer=(0, 0, 0)):          # (yarıçap, z) profilini döndür
    v, f = [], []
    for r, z in profil:
        for j in range(n): a = 2 * math.pi * j / n; q = r * (1 + (dalga(j, r, z) if dalga else 0)); v.append((q * math.cos(a), q * math.sin(a), z))
    for i in range(len(profil) - 1):
        for j in range(n): k = (j + 1) % n; f.append((i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j))
    me = bpy.data.meshes.new("d"); me.from_pydata(v, [], f); me.validate(); me.shade_smooth(); me.set_sharp_from_angle(angle=R(aci)); o = ekle(me, m, ust); o.location = yer; return o

def kutu(boyut, m, ust=None, yer=(0, 0, 0), pah=.03, parca=5):
    x, y, z = [b / 2 for b in boyut]; me = bpy.data.meshes.new("k")
    me.from_pydata([(a, b, c) for a in (-x, x) for b in (-y, y) for c in (-z, z)], [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
    o = ekle(me, m, ust); o.location = yer
    if pah: b = o.modifiers.new("p", "BEVEL"); b.width = pah; b.segments = parca; b.limit_method = "NONE"; me.shade_smooth()
    return o

def yazi(metin, boy, derin, m, ust, yer=(0, 0, 0), don=(0, 0, 0), kalin=500, pah=.012):
    c = bpy.data.curves.new("y", "FONT"); c.body = metin; c.size = boy; c.extrude = derin; c.bevel_depth = pah; c.bevel_resolution = 3; c.align_x = "CENTER"; c.align_y = "CENTER"
    c.font = bpy.data.fonts.load(YAZI.format("-ext" if any(ord(h) > 0x2000 for h in metin) else "", kalin), check_existing=True)
    o = ekle(c, m, ust); o.location = yer; o.rotation_euler = [R(a) for a in don]; return o


# ------------------------------------------------------------------ nesneler
def pompa(ust, damla=True):
    g = bos(don=(90, 0, 0), ust=ust)
    kalip(yol((3.1, -.16), (3.1, .34), (1.6, .62, .5, .8), (-.4, 1.12, -1.05, .98), (-1.5, .85, -1.5, .4), (-1.5, -.2, -.95, -.28), (-.2, -.36, .3, -.04), (1.6, .02, 3.1, -.16)), .46, .16, lake(), g)
    kalip(yol((.62, .9), (-.35, 1.22, -1.02, 1.07), (-1.5, .94, -1.52, .47), (-.9, .3), (-.2, .42, .62, .5)), .62, .13, altin(), g)
    for i in range(9): kutu((.07, .5, .8), kaucuk(), g, (1.02 + i * .2, .27 - i * .012, 0), .03).rotation_euler.z = R(-12)      # kabza dişleri
    tup(pruzsuz([(-.85, -.3, 0), (-.78, -.95, 0), (-.2, -1.32, 0), (1.1, -1.34, 0), (2.3, -1.05, 0), (2.85, -.45, 0), (2.95, -.05, 0)]), .105, altin(), g)
    kalip(yol((-.35, -.3), (-.08, -.3), (.25, -.68, 1.9, -.72), (1.98, -.86), (.1, -.94, -.35, -.3)), .2, .04, altin_mat(), g)
    for x in (-.55, .05): v = torna([(0, .03), (.09, .03), (.11, .01), (.11, -.05)], altin_mat(), g, 48, yer=(x, .72, .445)); kutu((.15, .025, .03), lake(), g, (x, .72, .475), 0).rotation_euler.z = R(35)
    n = pruzsuz([(-1.4, .5, 0), (-2.3, .5, 0), (-3.1, .22, 0), (-3.75, -.4, 0), (-4.15, -1.2, 0)], 40)
    tup(n, .215, altin(), g)
    def halka(i, r, k, m):
        t = (n[min(i + 1, len(n) - 1)] - n[i - 1]).normalized(); o = torna([(.1, -k), (r - .03, -k), (r, -k + .03), (r, k - .03), (r - .03, k), (.1, k)], m, g, 96); o.location = n[i]; o.rotation_mode = "QUATERNION"; o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(t)
    halka(6, .43, .1, altin_mat()); halka(14, .33, .07, altin()); halka(86, .27, .05, altin_mat()); halka(len(n) - 3, .245, .05, altin())
    yay = []
    for i in range(901):
        s = 14 + 70 * i / 900; k = int(s); p = n[k].lerp(n[k + 1], s - k); t = (n[k + 1] - n[k]).normalized(); d = t.cross(Vector((0, 0, 1))); a = i / 900 * 2 * math.pi * 17; yay.append(p + (d * math.cos(a) + Vector((0, 0, 1)) * math.sin(a)) * .27)
    tup(yay, .036, altin_mat(), g, kenar=4)
    for x, r, k, m in ((3.3, .36, .09, altin()), (3.5, .28, .14, altin_mat()), (3.73, .37, .1, altin())): o = torna([(.05, -k), (r - .03, -k), (r, -k + .03), (r, k - .03), (r - .03, k), (.05, k)], m, g, 6 if m.name == "altin_mat" else 96); o.location = (x, .09, 0); o.rotation_euler.y = R(90)
    if damla: damlacik(g, (-4.2, -1.72, 0), .23, True)
    return g

def damlacik(ust, yer, r, sarkik=False, dik=(-90, 0, 0)):                       # sarkan damla: üstü uzar
    p = []
    for i in range(41): a = math.pi * i / 40; s = math.sin(a); p.append((r * s * (1 - (.42 if sarkik else .22) * (i / 40) ** 1.6), -r * math.cos(a) * (1 if i < 20 else (1.9 if sarkik else 1.35))))
    o = torna(p, yakit(), ust, 96, 180, yer=yer); o.rotation_euler = [R(a) for a in dik]; return o

def hortum(noktalar, r=.27):
    p = pruzsuz(noktalar, 40); tup(p, r, kaucuk()); return p

def para(ust, yer=(0, 0, 0), don=(0, 0, 0), r=1., k=.16, simge="₺", m=None):
    g = bos(yer, don, r, ust); m = m or altin(); h = k / r / 2
    torna([(0, -h * .7), (.86, -h * .7), (.88, -h), (.986, -h), (1, -h + .014), (1, h - .014), (.986, h), (.88, h), (.86, h * .7), (0, h * .7)], m, g, 300, 25, lambda j, q, z: -.012 if q > .99 and j % 3 == 0 else 0)
    if simge:
        yazi(simge, 1.62, .035, m, g, (0, -.02, h * .72)); a = [(.76 * math.cos(2 * math.pi * i / 60), .76 * math.sin(2 * math.pi * i / 60)) for i in range(60)]
        me = bpy.data.meshes.new("n"); v, f = [], []
        for x, y in a: b = len(v); v += [(x + dx, y + dy, h * .7 + dz) for dx, dy, dz in ((-.014, -.014, 0), (.014, -.014, 0), (.014, .014, 0), (-.014, .014, 0), (0, 0, .02))]; f += [(b, b + 1, b + 4), (b + 1, b + 2, b + 4), (b + 2, b + 3, b + 4), (b + 3, b, b + 4)]
        me.from_pydata(v, [], f); ekle(me, m, g)
    return g

def deste(x, y, adet, r=.62, k=.13, taban=0., simge="₺", ust=None):
    s = random.Random(x * 97 + adet)
    for i in range(adet): para(ust, (x + s.uniform(-.025, .025), y + s.uniform(-.025, .025), taban + k * (i + .5)), (0, 0, s.uniform(0, 360)), r, k * .97, simge if i == adet - 1 else None)

def kulce(yer, don, olcek=1., ust=None):
    g = bos(yer, don, olcek, ust); W, D, H, s = 3.3, 1.5, .92, .24
    me = bpy.data.meshes.new("k"); a, b = W / 2, D / 2; c, d = a - s * .8, b - s
    me.from_pydata([(-a, -b, 0), (a, -b, 0), (a, b, 0), (-a, b, 0), (-c, -d, H), (c, -d, H), (c, d, H), (-c, d, H)], [], [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]); me.shade_smooth()
    o = ekle(me, altin(), g); m = o.modifiers.new("p", "BEVEL"); m.width = .085; m.segments = 7; m.limit_method = "NONE"
    kalip(yol((-1.12, -.36), (1.12, -.36), (1.2, -.36, 1.2, -.28), (1.2, .28), (1.2, .36, 1.12, .36), (-1.12, .36), (-1.2, .36, -1.2, .28), (-1.2, -.28), (-1.2, -.36, -1.12, -.36)), .0, .012, altin_mat(), g, H)
    yazi("999.9", .62, .014, altin(), g, (0, .1, H + .012), kalin=700); yazi("FINE GOLD", .21, .01, altin(), g, (0, -.2, H + .012), kalin=500); return g

def varil(ust):
    g = bos(ust=ust); r, h = 1.45, 2.1; p = [(0, -h), (r - .1, -h), (r - .1, -h - .07), (r + .02, -h - .07), (r + .02, -h + .08), (r, -h + .1)]
    for z in (-.72, .72): p += [(r, z - .16), (r + .035, z - .13), (r + .075, z - .05), (r + .075, z + .05), (r + .035, z + .13), (r, z + .16)]
    p += [(r, h - .1), (r + .02, h - .08), (r + .02, h + .07), (r - .1, h + .07), (r - .1, h - .03), (0, h - .03)]
    torna(p, altin_mat(), g, 200, 40); torna([(r + .004, -.44), (r + .008, -.43), (r + .008, .43), (r + .004, .44)], lake(), g, 200)
    for x, y, q in ((.75, -.45, .24), (-.8, .5, .13)): torna([(0, .12), (q * .8, .12), (q, .09), (q, 0)], altin(), g, 6 if q > .2 else 64, yer=(x, y, h - .03))
    return g

def mumlar(ust, tohum, adet=22, en=.34, egim=.0, g=1.6, boy=1., derin=.12):      # süs grafiği; gerçek fiyat verisi değildir
    s = random.Random(tohum); y = 0.
    for i in range(adet):
        d = s.gauss(egim, .42) * boy; m = (turkuaz if d > 0 else mercan)(g); x = (i - adet / 2) * en; k = max(abs(d), .07)
        kutu((en * .6, derin, k), m, ust, (x, 0, y + d / 2), .015, 2); kutu((en * .09, derin * .3, k + s.uniform(.15, .6) * boy), m, ust, (x, 0, y + d / 2 + s.uniform(-.1, .1)), 0); y += d

def kumsaati(ust):
    g = bos(ust=ust); H = 2.0
    def ic(z): a = abs(z) / H; return .085 + 1.02 * math.sin(min(1, a * 1.12) * math.pi / 2) ** 1.9 if a < .9 else 1.105 - .25 * ((a - .9) / .1) ** 2
    zs = [-H + 2 * H * i / 120 for i in range(121)]
    torna([(ic(z) + .055, z) for z in zs] + [(ic(z), z) for z in reversed(zs)] + [(ic(-H) + .055, -H)], cam(), g, 160, 180)
    ustk = .95; torna([(0, .03)] + [(ic(z) - .012, z) for z in [.03 + (ustk - .03) * i / 30 for i in range(31)]] + [(ic(ustk) * .55, ustk - .13), (.1, ustk - .34), (0, ustk - .36)], kum(), g, 128, 60)
    altk = -1.12; torna([(0, -H + .02)] + [(ic(z) - .012, z) for z in [-H + .02 + (altk + H - .02) * i / 20 for i in range(21)]] + [(ic(altk) * .5, altk + .3), (.12, altk + .56), (0, altk + .6)], kum(), g, 128, 60)
    tup([(0, 0, .1), (0, 0, altk + .55)], .02, kum(), g, kenar=4)
    for s in (1, -1): torna([(0, s * (H - .04)), (1.3, s * (H - .04)), (1.38, s * (H + .02)), (1.38, s * (H + .1)), (1.28, s * (H + .16)), (1.34, s * (H + .22)), (1.34, s * (H + .32)), (1.24, s * (H + .38)), (0, s * (H + .38))], altin(), g, 160, 28)
    for i in range(4):
        a = R(45 + 90 * i); x, y = 1.2 * math.cos(a), 1.2 * math.sin(a); torna([(.0, -H)] + [(.075 + .05 * math.exp(-(z / .16) ** 2) + .03 * math.exp(-((abs(z) - 1.5) / .1) ** 2), z) for z in zs] + [(0, H)], altin(), g, 48, 60, yer=(x, y, 0))
    return g

def buyutec(ust, icerik=True):                                                  # halka xz düzleminde; içindeki grafik camın hemen arkasında nettir
    g = bos(don=(90, 0, 0), ust=ust); r = 2.05
    torna([(r - .06, -.2), (r - .02, -.24), (r + .13, -.24), (r + .17, -.2), (r + .17, -.07), (r + .13, -.04), (r + .13, .04), (r + .17, .07), (r + .17, .2), (r + .13, .24), (r - .02, .24), (r - .06, .2), (r - .06, -.2)], altin(), g, 220, 40)
    K = 9.; e = K - math.sqrt(K * K - r * r); q = [r * .985 * i / 40 for i in range(41)]; z = lambda a: e - (K - math.sqrt(K * K - a * a))
    torna([(a, z(a) + .02) for a in q] + [(a, -z(a) - .02) for a in reversed(q)], mercek(), g, 160, 100)
    s = bos(don=(0, 0, -38), ust=g)
    torna([(0, 0), (.17, 0), (.17, .3), (.13, .34), (.13, .5), (.2, .54), (.22, .6), (.22, .74), (.17, .8)], altin(), s, 80, yer=(0, -r - .12, 0)).rotation_euler.x = R(90)
    torna([(.0, .78), (.17, .78), (.21, .95), (.25, 1.6), (.24, 2.6), (.2, 3.3), (0, 3.3)], lake(), s, 80, 50, yer=(0, -r - .12, 0)).rotation_euler.x = R(90)
    torna([(0, 3.28), (.23, 3.28), (.26, 3.34), (.26, 3.5), (.2, 3.62), (0, 3.66)], altin(), s, 80, yer=(0, -r - .12, 0)).rotation_euler.x = R(90)
    if icerik:
        torna([(0, 0), (r, 0)], malzeme("ekran", (.006, .045, .11), .5, 0, isik=.55), g, 120, yer=(0, 0, -.9)); ekran_duvari(bpy.data.materials["ekran"])
        def sinir(o):                                                            # halkanın dışına taşan parçayı at
            for c in list(o.children):
                x, _, zz = c.location; w = max(abs(v.co.z) for v in c.data.vertices)
                if math.hypot(x, abs(zz) + w) > r * .95: bpy.data.objects.remove(c)
        t = bos((0, 0, -.62), (-90, 0, 0), ust=g); a = bos((0, 0, -.35), ust=t); mumlar(a, 5, 30, .15, .02, 1.5, .5, .03); sinir(a)
        b = bos((0, .1, 0), ust=t); s2 = random.Random(3)
        for i in range(46): h = s2.uniform(.12, .62) * (.6 + .5 * math.sin(i / 6) ** 2); kutu((.055, .02, h), turkuaz(.45), b, ((i - 23) * .09, 0, -1.55 + h / 2), 0)
        sinir(b); c = [Vector(((i - 30) * .068, -.05, -.75 + .42 * math.sin(i / 7.5) + .012 * i)) for i in range(61)]
        for p in c[::1]:
            if math.hypot(p.x, p.z) < r * .93: torna([(0, .013), (.013, 0), (0, -.013)], malzeme("nokta", (1, .95, .85), .4, 0, isik=3.), t, 8, yer=p)
    return g

def ekran_duvari(m):                                                            # büyütecin içindeki bulanık monitörler
    n = m.node_tree; L = n.links.new; t = n.nodes.new("ShaderNodeTexBrick"); c = n.nodes.new("ShaderNodeTexCoord"); t.offset = 0
    for a, v in {"Color1": (.004, .030, .085, 1), "Color2": (.012, .115, .25, 1), "Mortar": (.003, .018, .05, 1), "Scale": 1., "Mortar Size": .16, "Mortar Smooth": 1., "Brick Width": 1.7, "Row Height": 1.15}.items(): t.inputs[a].default_value = v
    L(c.outputs["Object"], t.inputs["Vector"]); L(t.outputs[0], n.nodes["Principled BSDF"].inputs["Emission Color"])

def takvim(ust, rakamlar, yer, don):
    g = bos(yer, don, ust=ust)
    for i, h in enumerate(rakamlar):
        x = (i - .5) * 1.72; kutu((1.62, 1.62, 1.62), lake(), g, (x, 0, .81), .09, 6); yazi(h, 2.0, .03, altin(), g, (x, -.82, .80), (90, 0, 0), 500, .015)
    kutu((3.7, 1.95, .16), altin(), g, (0, 0, -.08), .05); return g


# ------------------------------------------------------------------ stüdyo
def isik(yer, hedef, boyut, guc, renk, gorunmez=True):
    l = bpy.data.lights.new("i", "AREA"); l.shape = "RECTANGLE"; l.size, l.size_y = boyut; l.energy = guc; l.color = renk; o = bpy.data.objects.new("i", l); bpy.context.scene.collection.objects.link(o)
    o.location = yer; o.rotation_euler = (Vector(hedef) - Vector(yer)).to_track_quat("-Z", "Y").to_euler(); o.visible_camera = o.visible_transmission = not gorunmez; return o

def zemin(z, parlak=.12):                                                        # siyah parlak masa; arkaya doğru saydamlaşır
    me = bpy.data.meshes.new("z"); me.from_pydata([(-60, -14, 0), (60, -14, 0), (60, 60, 0), (-60, 60, 0)], [], [(0, 1, 2, 3)]); m = malzeme("masa", (.004, .003, .0025), parlak, 0, doku=.6, kabart=.01); n = m.node_tree; L = n.links.new
    c = n.nodes.new("ShaderNodeTexCoord"); a = n.nodes.new("ShaderNodeSeparateXYZ"); r = n.nodes.new("ShaderNodeMapRange"); r.inputs["From Min"].default_value = 5; r.inputs["From Max"].default_value = 26; r.inputs["To Min"].default_value = 1; r.inputs["To Max"].default_value = 0
    L(c.outputs["Object"], a.inputs[0]); L(a.outputs["Y"], r.inputs["Value"]); L(r.outputs[0], n.nodes["Principled BSDF"].inputs["Alpha"]); ekle(me, m).location.z = z

def isiltilar(tohum, adet, kutusu, r=(.03, .09), g=4.):                           # uzak ışık noktaları: bulanıkken yuvarlak ışıltı olur
    s = random.Random(tohum)
    for _ in range(adet * 3 // 5): q = s.uniform(*r); torna([(q * math.sin(math.pi * i / 8), q * math.cos(math.pi * i / 8)) for i in range(9)], kor(g), None, 24, 180, yer=[s.uniform(a, b) for a, b in kutusu])

def kamera(f=.05, odak=None, yukseklik=0., yan=0., hedef=(0, 0, 0), kayma=0., uzak=28.):
    c = bpy.data.cameras.new("k"); o = bpy.data.objects.new("k", c); bpy.context.scene.collection.objects.link(o); bpy.context.scene.camera = o
    y = Vector((math.sin(R(yan)) * math.cos(R(yukseklik)), -math.cos(R(yan)) * math.cos(R(yukseklik)), math.sin(R(yukseklik)))); o.location = Vector(hedef) + y * uzak; o.rotation_euler = (-y).to_track_quat("-Z", "Y").to_euler()
    c.sensor_fit = "VERTICAL"; c.sensor_height = 36; c.lens = 36 * uzak / 10; c.shift_y = kayma; c.dof.use_dof = True; c.dof.aperture_fstop = f; c.dof.aperture_blades = 0
    c.dof.focus_distance = -(Vector(odak or hedef) - o.location).dot(y); c.clip_end = 300

def studyo(amber=1., ana=1., kenar=1., on=0.):
    if on: isik((2, -15, 8), (0, 0, -3), (13, 4), 1500 * on, (1, .86, .70))                       # düz ön yüzler için geniş ön ışık
    isik((-7, -9, 9), (0, 0, -1), (6, 3), 1700 * ana, (1, .93, .84)); isik((10, 2, 7), (0, 0, -1), (3, 9), 2600 * amber, (1, .55, .2)); isik((-9, 5, 1), (0, 0, -1), (1.2, 9), 1100 * kenar, (1, .86, .7))
    isik((2, -14, -7), (0, 0, -1), (9, 1.5), 420 * ana, (1, .7, .42)); isik((0, 9, 9), (0, 0, -1), (10, 1.4), 1500 * kenar, (1, .78, .5)); isik((6, -12, 3), (0, 0, -1), (.7, 7), 600 * ana, (1, .95, .9))


# ------------------------------------------------------------------ sahneler
def benzin1():
    studyo(); g = bos((.75, 0, -1.35), (-8, 4, 33), .97); pompa(g); bpy.context.view_layer.update(); u = g.matrix_world @ Vector((3.75, 0, .09)); d = (g.matrix_world @ Vector((4.75, 0, .09)) - u)
    hortum([u, u + d, u + d * 2.4 + Vector((0, 0, -.5)), u + d * 4 + Vector((0, 0, -2.4))], .29)
    for x, y, n in ((-3.6, 13, 9), (-1.2, 16, 17), (1.6, 14, 24), (4.4, 17, 32)): deste(x, y, n, 1.05, .2, -6)
    isiltilar(2, 16, ((-7, 7), (14, 22), (-6, -.5))); kamera(.055, odak=(-1.5, -1, -1), yukseklik=4)

def benzin2():
    studyo(1.1); g = bos((5.0, 1.2, .3), (-4, 0, 30), 1.7); pompa(g, False); bpy.context.view_layer.update(); u = g.matrix_world @ Vector((-4.2, 0, -1.72)); damlacik(None, u + Vector((0, 0, .1)), .42, True, (0, 0, 0)); damlacik(None, u + Vector((-.08, 0, -1.7)), .3, False, (0, 0, 0))
    q = [i * .03 for i in range(420)]; dalga = lambda a: .16 * math.sin(a * 5.2 - .6) * math.exp(-a * .55) * min(1, a * 1.6) + .34 * math.exp(-(a / .2) ** 2)
    torna([(a, dalga(a)) for a in q], malzeme("sivi_altin", (.95, .55, .22), .07, 1), None, 200, 180, yer=(u.x - .08, u.y, -4.15))
    isiltilar(4, 26, ((-8, 8), (14, 24), (-3, -.5)), (.04, .13)); kamera(.045, odak=u, yukseklik=12, kayma=-.045)

def benzin3():
    studyo(); zemin(-4.3); g = bos((2.3, .3, -.45), (-4, 0, 20), .9); pompa(g, False); bpy.context.view_layer.update(); u = g.matrix_world @ Vector((-4.2, 0, -1.3)); s = random.Random(8)
    for i, (dz, a) in enumerate(((-.52, 62), (-1.02, 25))): para(None, (u.x + s.uniform(-.14, .14), u.y, u.z + dz), (a, s.uniform(-30, 30), s.uniform(0, 360)), .5, .1)
    deste(u.x, u.y, 5, .72, .15, -4.3); deste(u.x + 1.75, u.y + .3, 10, .72, .15, -4.3); deste(u.x + 3.5, u.y + .1, 4, .72, .15, -4.3); deste(u.x + 4.3, u.y + 5, 26, .9, .18, -4.3); deste(u.x - 2, u.y + 6, 16, .9, .18, -4.3)
    para(None, (u.x + 1.5, u.y - 1.9, -4.22), (0, 0, 20), .62, .13); isiltilar(5, 14, ((-7, 7), (14, 22), (-3, -.5))); kamera(.06, odak=(u.x, u.y - .4, -2), yukseklik=9, kayma=-.075)

def benzin4():
    studyo(1.15); zemin(-4.2); varil(bos((1.1, .6, -2.05), (0, 0, 24), .98)); varil(bos((-3.4, 8, -2.5), (0, 0, 60), .77)); varil(bos((5.6, 10, -2.5), (0, 0, 10), .77))
    para(None, (-1.55, -1.25, -3.47), (62, 0, 10), .82, .17, "$"); deste(-2.7, -.2, 5, .7, .15, -4.2, "$"); mumlar(bos((0, 17, -2.4), olcek=1.4), 7, 26, .5, .0, 1.2); kamera(.06, odak=(-.4, -.8, -2), yukseklik=8, kayma=-.07)

def altin1():
    studyo(.9, on=1); zemin(-4.1); kulce((-1.35, .2, -4.1), (0, 0, 12), 1.12); kulce((2.3, .9, -4.1), (0, 0, -8), 1.12); kulce((.55, .55, -3.05), (0, 0, 24), 1.12)
    para(None, (-2.75, -1.75, -4.03), (0, 0, 40), .6, .13, "$"); para(None, (-1.75, -2.3, -4.03), (0, 0, 10), .6, .13, "$"); mumlar(bos((0, 15, -3.9), olcek=1.5), 7, 24, .52, -.02, 1.3); isiltilar(3, 14, ((-7, 7), (13, 20), (-4, -.5))); kamera(.09, odak=(.3, -.6, -2.8), yukseklik=12, kayma=-.07)

def altin2():
    studyo(1.1, on=1); zemin(-3.9); kulce((.7, .4, -3.9), (0, 0, -32), 1.7); c = bos((-.2, 3.4, -.55), (0, 0, 0), .95); mumlar(c, 4, 26, .36, -.16, 1.7, .8); kamera(.1, odak=(.2, -1., -2.6), yukseklik=10, kayma=-.08)

def altin3():
    studyo(1.2, on=.6); zemin(-4.2); para(None, (.9, 0, -2.0), (76, 0, 22), 2.18, .36, "%"); deste(-2.5, .9, 6, .8, .17, -4.2, "$"); deste(3.6, 5, 15, .9, .19, -4.2, "$"); deste(-3.4, 7, 24, .9, .19, -4.2, "$"); isiltilar(9, 18, ((-7, 7), (12, 20), (-3, -.5))); kamera(.06, odak=(.6, -.6, -2), yukseklik=6, kayma=-.07)

def altin4():
    studyo(1.1); zemin(-4.45); kumsaati(bos((1.5, 0, -2.13), (0, 0, 18), .97)); para(None, (-1.55, -.7, -4.38), (0, 0, 15), .66, .14, "$"); deste(-2.75, .5, 4, .66, .14, -4.45, "$"); mumlar(bos((-1, 16, -4.3), olcek=1.5), 31, 24, .52, .03, 1.1); isiltilar(6, 14, ((-7, 7), (13, 20), (-4, -.5))); kamera(.06, odak=(1.2, -.8, -2), yukseklik=5, kayma=-.075)

def not1():
    studyo(); buyutec(bos((-.1, 0, -1.3), (0, -4, 14), 1.08)); mumlar(bos((0, 14, -2.5), olcek=1.7), 17, 24, .5, .02, 1.0); isiltilar(12, 18, ((-7, 7), (12, 20), (-6, -.5))); kamera(.06, odak=(0, 0, -1.4), yukseklik=2)

def not2():
    studyo(1.1, on=.5); zemin(-4.1); takvim(None, "15", (-1.0, -.3, -3.94), (0, 0, 16)); takvim(None, "16", (2.0, 3.6, -3.94), (0, 0, -12)); isiltilar(14, 20, ((-7, 7), (12, 20), (-3, -.5))); kamera(.17, odak=(-1, -1.1, -2.4), yukseklik=9, kayma=-.07)

def not3():
    studyo(1.15); buyutec(bos((1.75, 0, -1.55), (0, 24, -24), 1.28)); mumlar(bos((0, 13, -3), olcek=1.7), 23, 24, .5, .05, 1.0); isiltilar(15, 16, ((-7, 7), (12, 20), (-6, 0))); kamera(.06, odak=(1.4, -.4, -2), yukseklik=2)

def fon(isiklar):                                                                # kameranın arkasındaki amber geçiş: (x, z, yarıçap, güç), kare birimiyle
    k = bpy.context.scene.camera; U = 70.; o = U / 28; me = bpy.data.meshes.new("f"); me.from_pydata([(-6 * o, -7 * o, 0), (6 * o, -7 * o, 0), (6 * o, 7 * o, 0), (-6 * o, 7 * o, 0)], [], [(0, 1, 2, 3)])
    m = bpy.data.materials.new("fon"); m.use_nodes = True; n = m.node_tree; n.nodes.clear(); L = n.links.new; c = n.nodes.new("ShaderNodeTexCoord"); top = None
    for x, z, r, g in isiklar:
        h = n.nodes.new("ShaderNodeVectorMath"); h.operation = "DISTANCE"; h.inputs[1].default_value = (x * o, z * o, 0); L(c.outputs["Object"], h.inputs[0])
        d = n.nodes.new("ShaderNodeMapRange"); d.interpolation_type = "SMOOTHERSTEP"; d.inputs["From Max"].default_value = r * o; d.inputs["To Min"].default_value = g; d.inputs["To Max"].default_value = 0; L(h.outputs["Value"], d.inputs["Value"])
        if top: a = n.nodes.new("ShaderNodeMath"); L(top, a.inputs[0]); L(d.outputs[0], a.inputs[1]); top = a.outputs[0]
        else: top = d.outputs[0]
    r = n.nodes.new("ShaderNodeValToRGB"); e = r.color_ramp.elements; e[0].color = (.0012, .0004, .0004, 1); e[1].color = (.24, .080, .014, 1)
    for p, q in ((.3, (.018, .0035, .001, 1)), (.6, (.09, .026, .004, 1))): e.new(p).color = q
    y = n.nodes.new("ShaderNodeEmission"); b = n.nodes.new("ShaderNodeOutputMaterial"); L(top, r.inputs[0]); L(r.outputs[0], y.inputs[0]); L(y.outputs[0], b.inputs[0])
    f = ekle(me, m); f.parent = k; f.location = (0, k.data.shift_y * 10 * o, -U); f.visible_diffuse = f.visible_glossy = False

FON = {"1": [(-.4, 6.2, 6.4, .8)], "2": [(5.2, 3.6, 6.4, 1.)], "3": [(5.4, 1.4, 6.2, 1.)], "4": [(5.0, 4.2, 6.6, .95), (-5.4, -4.6, 4.4, .5)]}
SAHNE = {k: v for k, v in globals().items() if k[-1:].isdigit() and callable(v)}

if __name__ == "__main__":
    a = sys.argv[1:]; w = int(a[2]) if len(a) > 2 else 1600; bpy.ops.wm.read_factory_settings(use_empty=True); s = bpy.context.scene
    d = bpy.data.worlds.new("d"); s.world = d; d.use_nodes = True; d.node_tree.nodes["Background"].inputs[0].default_value = (.06, .035, .015, 1); d.node_tree.nodes["Background"].inputs[1].default_value = .25
    SAHNE[a[0]](); fon(FON[a[0][-1]])
    s.render.engine = "CYCLES"; c = s.cycles; c.device = "CPU"; c.samples = int(a[3]) if len(a) > 3 else 160; c.use_adaptive_sampling = True; c.adaptive_threshold = .02; c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"; c.max_bounces = 10; c.transmission_bounces = 10; c.sample_clamp_indirect = 6; c.caustics_reflective = c.caustics_refractive = False
    r = s.render; r.resolution_x, r.resolution_y, r.resolution_percentage = w, w * 5 // 4, 100; r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"; r.filepath = os.path.abspath(a[1])
    s.view_settings.view_transform = "Khronos PBR Neutral"; bpy.ops.render.render(write_still=True)
