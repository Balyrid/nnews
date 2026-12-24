// Tariften 3D sahne: Claude nesneyi parça listesi olarak yazar, burası onu markanın karanlık stüdyosunda ışın izleyerek çizer.
// Eksenler Blender sahneleriyle aynı: x sağ, y izleyiciden uzağa, z yukarı; kare 8×10 birim. Tarif yalnızca veridir, kod çalıştırılmaz.
import * as T from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { toCreasedNormals, mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { WebGLPathTracer, PhysicalCamera } from "three-gpu-pathtracer";
import HARF from "./harfler.json";

const R = Math.PI / 180, V = (x, y, z) => new T.Vector3(x, y, z);
const renk = (r, g, b) => new T.Color().setRGB(r, g, b);
const mal = (c, roughness, metalness, k = {}) => new T.MeshPhysicalMaterial({ color: renk(...c), roughness, metalness, ...k });
const isikli = (c, g) => mal([0, 0, 0], .5, 0, { emissive: renk(...c), emissiveIntensity: g });
const MALZEME = {
  altin: () => mal([.95, .59, .33], .17, 1), altin_mat: () => mal([.93, .58, .34], .32, 1), altin_koyu: () => mal([.42, .23, .08], .32, 1), bakir: () => mal([.90, .36, .20], .2, 1),
  gumus: () => mal([.80, .80, .82], .2, 1), celik: () => mal([.38, .38, .41], .3, 1), siyah: () => mal([.006, .005, .005], .2, 0, { clearcoat: 1, clearcoatRoughness: .05 }), mat_siyah: () => mal([.014, .012, .011], .55, 0),
  beyaz: () => mal([.78, .72, .63], .38, 0, { clearcoat: .5 }), krem: () => mal([.62, .48, .32], .6, 0), cam: () => mal([1, 1, 1], 0, 0, { transmission: 1, ior: 1.46 }), amber_cam: () => mal([1, .50, .12], .02, 0, { transmission: 1, ior: 1.4 }),
  isik: () => isikli([1, .42, .09], 5), turkuaz: () => isikli([.02, .62, .68], 1.3), mercan: () => isikli([.95, .19, .12], 1.3), yesil: () => mal([.02, .16, .07], .4, 0, { clearcoat: .6 }), kirmizi: () => mal([.45, .03, .02], .32, 0, { clearcoat: .8 }), mavi: () => mal([.01, .07, .22], .32, 0, { clearcoat: .8 }), kahve: () => mal([.10, .035, .012], .45, 0, { clearcoat: .3 }),
};

// ---------------------------------------------------------------- tarifi okurken sınırla: bozuk değer sahneyi düşürmesin
const s = (v, on = 0, a = -40, b = 40) => { v = +v; return Number.isFinite(v) ? Math.min(b, Math.max(a, v)) : on; };
const u3 = (v, on = 0) => Array.isArray(v) ? [0, 1, 2].map(i => s(v[i], on, -360, 360)) : typeof v === "number" ? [v, v, v] : [on, on, on];
const nokta = (v, n, en) => { const l = (Array.isArray(v) ? v : []).filter(p => Array.isArray(p) && p.length >= n).slice(0, en).map(p => p.map(a => s(a))); if (l.length < 2) throw Error("nokta listesi eksik"); return l; };
const kirik = (g, a = 32) => toCreasedNormals(g.index ? g.toNonIndexed() : g, a * R);
const cizgi = (y, p) => { y.moveTo(p[0][0], p[0][1]); for (const a of p.slice(1)) a.length >= 6 ? y.bezierCurveTo(...a.slice(0, 6)) : a.length >= 4 ? y.quadraticCurveTo(...a.slice(0, 4)) : y.lineTo(a[0], a[1]); return y; };
const kabart = (sekil, kalinlik, pah) => { pah = Math.min(pah, kalinlik * .45); const g = new T.ExtrudeGeometry(sekil, { depth: Math.max(.001, kalinlik - 2 * pah), bevelEnabled: pah > 0, bevelThickness: pah, bevelSize: pah, bevelOffset: -pah, bevelSegments: 4, curveSegments: 14 }); g.translate(0, 0, pah - kalinlik / 2); return kirik(g); };
function yazi(metin, boy, derin) {
  let x = 0; const g = [];
  for (const h of String(metin).slice(0, 14)) {
    const k = HARF[h]; if (!k) { x += .3; continue; } const yol = new T.ShapePath(); let p = [0, 0];
    for (const [t, ...a] of k[1]) { if (t === "M") yol.moveTo(...a); else if (t === "L") yol.lineTo(...a); else if (t === "Q") yol.quadraticCurveTo(...a); else yol.bezierCurveTo(...a); p = a.slice(-2); }
    const alan = q => T.ShapeUtils.area(q.getPoints(6)), alt = yol.subPaths, en = alt.reduce((m, q) => Math.abs(alan(q)) > Math.abs(m) ? alan(q) : m, 0);
    const dis = alt.filter(q => alan(q) * en > 0).map(q => { const w = new T.Shape(); w.curves = q.curves; return w; });
    for (const q of alt.filter(q => alan(q) * en < 0)) { const [n] = q.getPoints(4), ev = dis.find(w => icinde(n, w.getPoints(10))) || dis[0], w = new T.Path(); w.curves = q.curves; ev.holes.push(w); }
    if (dis.length) { const y = kabart(dis, derin / boy, .012); y.translate(x, 0, 0); g.push(y); } x += k[0];
  }
  if (!g.length) throw Error("yazı boş"); const m = mergeGeometries(g); m.translate(-x / 2, -.35, 0); m.scale(boy, boy, boy); return m;
}
const icinde = (p, c) => { let i = false; for (let a = 0, b = c.length - 1; a < c.length; b = a++) if (c[a].y > p.y !== c[b].y > p.y && p.x < (c[b].x - c[a].x) * (p.y - c[a].y) / (c[b].y - c[a].y) + c[a].x) i = !i; return i; };
const torna = (p, aci = 30, n = 128, yay = 360) => { const g = new T.LatheGeometry(p.map(a => new T.Vector2(Math.max(0, a[0]), a[1])), Math.ceil(n * yay / 360), 0, yay * R); g.rotateX(90 * R); return kirik(g, aci); };
const yumusak = (p, n = 10) => new T.CatmullRomCurve3(p.map(a => V(a[0], a[1], a[2] || 0)), false, "catmullrom", .5).getPoints((p.length - 1) * n);

const BICIM = {
  kutu: k => { const [x, y, z] = u3(k.boyut, 1).map(a => Math.max(.01, Math.abs(a))), p = Math.min(s(k.pah, .04, 0, 5), Math.min(x, y, z) * .49); return p > .002 ? new RoundedBoxGeometry(x, y, z, 4, p) : new T.BoxGeometry(x, y, z); },
  silindir: k => { const r = s(k.r, .5, .005), r2 = k.r2 === undefined ? r : s(k.r2, r, 0), h = s(k.h, 1, .005), p = Math.min(s(k.pah, .03, 0, 2), h * .45, r * .5, r2 ? r2 * .5 : 9), b = Math.round(s(k.kenar, 128, 3, 128)); return torna([[0, -h / 2], [r - p, -h / 2], ...(p ? [[r - p * .3, -h / 2 + p * .3], [r, -h / 2 + p]] : []), ...(r2 ? [...(p ? [[r2, h / 2 - p], [r2 - p * .3, h / 2 - p * .3]] : [[r2, h / 2]]), [r2 - p, h / 2]] : []), [0, h / 2]], b < 20 ? 20 : 50, b); },
  kure: k => torna(Array.from({ length: 49 }, (_, i) => [Math.sin(Math.PI * i / 48) * s(k.r, .5, .005), -Math.cos(Math.PI * i / 48) * s(k.r, .5, .005)]), 180),
  halka: k => new T.TorusGeometry(s(k.R, 1, .01), s(k.r, .1, .003), 28, 128, s(k.yay, 360, 5, 360) * R),
  torna: k => torna(nokta(k.profil, 2, 80), s(k.keskin, 30, 1, 180), Math.round(s(k.kenar, 128, 3, 200)), s(k.yay, 360, 5, 360)),
  tup: k => { const r = s(k.r, .05, .002, 5), p = nokta(k.noktalar, 2, 60), c = k.koseli ? p.map(a => V(a[0], a[1], a[2] || 0)) : yumusak(p), y = new T.CatmullRomCurve3(c, false, "catmullrom", k.koseli ? 0 : .5), g = [new T.TubeGeometry(y, Math.min(400, c.length * (k.koseli ? 12 : 2)), r, 20, false)]; for (const u of [c[0], c[c.length - 1]]) g.push(new T.SphereGeometry(r, 20, 14).translate(u.x, u.y, u.z)); return mergeGeometries(g); },
  kalip: k => { const y = cizgi(new T.Shape(), nokta(k.sekil, 2, 120)); for (const d of (Array.isArray(k.delikler) ? k.delikler : []).slice(0, 24)) y.holes.push(Number.isFinite(d?.r) ? new T.Path().absarc(s(d.x), s(d.y), s(d.r, .1, .01), 0, 7, true) : cizgi(new T.Path(), nokta(d, 2, 80))); return kabart(y, s(k.kalinlik, .3, .005), s(k.pah, .03, 0, 2)); },
  yazi: k => yazi(k.metin ?? "₺", s(k.boy, 1, .05), s(k.derin, .08, .005)),
};
const parca = (g, m) => new T.Mesh(g, m);
function para(m, simge, r, h, ust = true) {
  const g = new T.Group(), a = h / 2; g.add(parca(torna([[0, -a * .7], [.86 * r, -a * .7], [.88 * r, -a], [.986 * r, -a], [r, -a + .014], [r, a - .014], [.986 * r, a], [.88 * r, a], [.86 * r, a * .7], [0, a * .7]], 25), m));
  if (simge && ust && HARF[simge]) { const y = parca(yazi(simge, 1.5 * r, .07 * r), m); y.position.z = a * .7 + .02 * r; g.add(y); } return g;
}
export function rastgele(t) { let a = t * 2654435761 >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let x = Math.imul(a ^ a >>> 15, 1 | a); x = x + Math.imul(x ^ x >>> 7, 61 | x) ^ x; return ((x ^ x >>> 14) >>> 0) / 4294967296; }; }
function deste(m, simge, r, adet, tohum) { const g = new T.Group(), q = rastgele(tohum), h = r * .21; for (let i = 0; i < adet; i++) { const p = para(m, simge, r, h * .96, i === adet - 1); p.position.set((q() - .5) * r * .08, (q() - .5) * r * .08, h * (i + .5)); p.rotation.z = q() * 6; g.add(p); } return g; }

function kur(liste, malz, sayac, derinlik = 0) {
  const g = new T.Group(); if (derinlik > 4) return g;
  for (const k of (Array.isArray(liste) ? liste : []).slice(0, 80)) {
    if (!k || typeof k !== "object") continue;
    const yap = i => {
      if (++sayac.n > 600) return null; const m = malz(k.malzeme); let o;
      try { o = k.tur === "grup" ? kur(k.parcalar, malz, sayac, derinlik + 1) : k.tur === "para" ? para(m, k.simge, s(k.r, .6, .05), s(k.h, .13, .01)) : k.tur === "deste" ? deste(m, k.simge, s(k.r, .6, .05), Math.round(s(k.adet, 5, 1, 24)), i + 3) : BICIM[k.tur] ? parca(BICIM[k.tur](k), m) : null; } catch (e) { sayac.hata.push(`${k.tur}: ${e.message}`); return null; }
      if (!o) { sayac.hata.push(`bilinmeyen tür: ${String(k.tur).slice(0, 20)}`); return null; }
      const b = new T.Group(); b.add(o); b.position.set(...u3(k.yer)); b.rotation.set(...u3(k.don).map(a => a * R), "ZYX"); b.scale.set(...u3(k.olcek, 1).map(a => Math.min(20, Math.max(.01, Math.abs(a) || 1)))); return b;
    };
    const t = k.tekrar && typeof k.tekrar === "object" ? k.tekrar : null, n = t ? Math.round(s(t.adet, 1, 1, 60)) : 1;
    for (let i = 0; i < n; i++) {
      const o = yap(i); if (!o) break; const w = new T.Group(); w.add(o);
      if (t?.cember) w.rotation.z = i / n * 2 * Math.PI; else if (t) { w.position.set(...u3(t.kay).map(a => a * i)); w.rotation.set(...u3(t.don).map(a => a * R * i), "ZYX"); }
      g.add(w);
    }
  }
  return g;
}

// ---------------------------------------------------------------- stüdyo (nesneler.py ile aynı ışık, zemin ve kamera)
const alan = (yer, hedef, [w, h], guc, c) => { const l = new T.RectAreaLight(renk(...c), guc / (Math.PI * w * h), w, h); l.up.set(0, 0, 1); l.position.set(...yer); l.lookAt(...hedef); return l; };
const FON = { orta: [[-.4, 6.2, 6.4, .8]], sag: [[5.2, 3.6, 6.4, 1]], sag_alt: [[5.4, 1.4, 6.2, 1]], cift: [[5, 4.2, 6.6, .95], [-5.4, -4.6, 4.4, .5]] };
function onIsik() {                                                           // yalnızca izleyici tarafından gelen yumuşak sıcak ışık; masa bunu yansıtmaz
  const w = 128, h = 64, d = new Float32Array(w * h * 4);
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { const f = Math.PI * (1 - (j + .5) / h), t = ((i + .5) / w - .5) * 2 * Math.PI, y = Math.cos(f), z = Math.sin(f) * Math.sin(t), u = Math.max(0, -y * .8 + z * .45), k = u * u * .42 + .003; d.set([k, k * .62, k * .34, 1], (j * w + i) * 4); }
  const t = new T.DataTexture(d, w, h, T.RGBAFormat, T.FloatType, T.EquirectangularReflectionMapping, T.RepeatWrapping, T.ClampToEdgeWrapping, T.LinearFilter, T.LinearFilter); t.needsUpdate = true; return t;
}
const ZEMIN = -4.2, UZAK = 28;
function sahneKur(tarif, tohum) {
  const sahne = new T.Scene(), sayac = { n: 0, hata: [] }, M = {}, malz = a => { a = MALZEME[a] ? a : "altin"; return M[a] ||= MALZEME[a](); }, q = rastgele(tohum);
  sahne.background = null; const cevre = onIsik(); sahne.environment = cevre;
  const uzaktakiler = new T.Group();
  for (const l of [[[2, -15, 8], [0, 0, -3], [13, 4], 1000, [1, .86, .70]], [[-7, -9, 9], [0, 0, -1], [6, 3], 1700, [1, .93, .84]], [[10, 2, 7], [0, 0, -1], [3, 9], 2850, [1, .55, .2]], [[-9, 5, 1], [0, 0, -1], [1.2, 9], 1100, [1, .86, .7]], [[2, -14, -7], [0, 0, -1], [9, 1.5], 420, [1, .7, .42]], [[0, 9, 9], [0, 0, -1], [10, 1.4], 1500, [1, .78, .5]], [[6, -12, 3], [0, 0, -1], [.7, 7], 600, [1, .95, .9]]]) sahne.add(alan(...l));
  const egim = s(tarif.bakis, 7, 2, 24), kam = new PhysicalCamera(2 * Math.atan(5 / UZAK) / R, .8, .1, 300), y = V(0, -Math.cos(egim * R), Math.sin(egim * R)); kam.up.set(0, 0, 1); kam.position.copy(y).multiplyScalar(UZAK); kam.lookAt(0, 0, 0); kam.setViewOffset(800, 1000, 0, 70, 800, 1000); kam.updateProjectionMatrix(); kam.updateMatrixWorld(true);
  const izd = p => { const a = p.clone().project(kam); return [(a.x + 1) / 2, (1 - a.y) / 2]; };
  // nesneyi yazının altındaki alana sığdır: x %9–%93, y %41–%86
  const ic = kur(tarif.parcalar, malz, sayac), don = new T.Group(), nesne = new T.Group(); don.add(ic); don.rotation.z = s(tarif.don, 20, -180, 180) * R; nesne.add(don); sahne.add(nesne); nesne.updateMatrixWorld(true);
  const kose = []; ic.traverse(o => { if (!o.isMesh) return; const p = o.geometry.attributes.position, adim = Math.max(1, Math.floor(p.count / 400)); for (let i = 0; i < p.count; i += adim) kose.push(V(0, 0, 0).fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld)); });
  if (!kose.length) throw Error("tarifte çizilebilir parça yok: " + sayac.hata.slice(0, 3).join("; "));
  const kut = new T.Box3().setFromPoints(kose), orta = kut.getCenter(V()), taban = V(orta.x, orta.y, tarif.havada ? orta.z : kut.min.z), merkez = V(s(tarif.kaydir, .35, -1.5, 1.5), .3, tarif.havada ? -1.7 : ZEMIN);
  let o = 1; const sinir = k => { let a = [9, -9, 9, -9]; for (const p of kose) { const [x, z] = izd(p.clone().sub(taban).multiplyScalar(k).add(merkez)); a = [Math.min(a[0], x), Math.max(a[1], x), Math.min(a[2], z), Math.max(a[3], z)]; } return a; };
  { let az = .001, cok = 60; for (let i = 0; i < 26; i++) { o = Math.sqrt(az * cok); const [a, b, c, d] = sinir(o); b - a < .80 && c > .425 && d < .90 ? az = o : cok = o; } o = az; }
  { const [a, b] = sinir(o); if (b > .93) merkez.x -= (b - .93) * 8; if (a < .08) merkez.x += (.08 - a) * 8; }
  nesne.scale.setScalar(o); nesne.position.copy(merkez).sub(taban.clone().multiplyScalar(o)); nesne.updateMatrixWorld(true);
  let son = sinir(o); const para = !tarif.havada && tarif.paralar !== false;
  if (para && son[1] - son[0] < .56) { merkez.x += Math.min(1.1, (.92 - son[1]) * 8); nesne.position.copy(merkez).sub(taban.clone().multiplyScalar(o)); nesne.updateMatrixWorld(true); son = sinir(o); }
  if (!tarif.havada) {                                                       // parlak siyah masa, arkaya doğru saydamlaşır
    const n = 256, d = new Uint8Array(n * 4); for (let i = 0; i < n; i++) { const Y = -14 + 74 * i / (n - 1), a = 255 * Math.min(1, Math.max(0, 1 - (Y - 5) / 21)); d.set([a, a, a, 255], i * 4); } const t = new T.DataTexture(d, 1, n); t.minFilter = t.magFilter = T.LinearFilter; t.needsUpdate = true;
    const g = new T.PlaneGeometry(120, 74); g.translate(0, 23, ZEMIN - .004); sahne.add(parca(g, mal([.004, .003, .0025], .13, 0, { alphaMap: t, transparent: true })));
    if (para) for (const [x, yy, n] of son[0] > .4 ? [[-2.6, .6, 6], [-1.5, -1.1, 3]] : son[0] > .32 ? [[-2.75, .4, 5]] : son[1] < .66 ? [[3, .8, 5]] : []) { const p = deste(malz("altin"), HARF[tarif.paralar] ? tarif.paralar : "₺", .72, n, x * 9 + 50); p.position.set(x, yy, ZEMIN); sahne.add(p); }
  }
  const mum = { yukselis: 1.7, dusus: -1.7, yatay: 0 }[tarif.mumlar]; if (mum !== undefined) { let z = 0; const g = new T.Group(), dizi = () => { const a = Array.from({ length: 24 }, () => (q() + q() + q() - 1.5) * .8), o = a.reduce((x, y) => x + y) / 24; return a.map(x => x - o + mum / 24); }, ara = (a, i, j) => a.slice(i, j).reduce((x, y) => x + y, 0), puan = a => Math.abs(ara(a, 4, 20) - mum * .8) + Math.abs(ara(a, 4, 12) - mum * .4) + 3 * Math.max(0, ...a.map((_, i) => i < 3 || i > 21 ? 0 : (i < 12 ? -ara(a, i, 12) : ara(a, 12, i)) - Math.abs(mum) * .4 - .5)), f = Array.from({ length: 200 }, dizi).sort((a, b) => puan(a) - puan(b))[0]; for (let i = 0; i < 24; i++) { const e = f[i], h = Math.max(Math.abs(e), .07), m = malz(e > 0 ? "turkuaz" : "mercan"), x = (i - 12) * .52; for (const [w, b] of [[.31, h], [.05, h + .2 + q() * .4]]) { const k = parca(new T.BoxGeometry(w, .1, b), m); k.position.set(x, 0, z + e / 2); g.add(k); } z += e; } g.scale.setScalar(1.5); g.position.set(0, 16, -3.95 - mum * .75); uzaktakiler.add(g); }
  for (let i = 0; i < 9; i++) { const k = parca(new T.IcosahedronGeometry(.03 + q() * .06, 2), malz("isik")); k.position.set(-7 + q() * 14, 12 + q() * 8, -4 + q() * 3.5); uzaktakiler.add(k); }
  sahne.updateMatrixWorld(true); const on = V(0, -kut.getSize(V()).y * .22 * o, 0).add(V(merkez.x, merkez.y, -2)); kam.focusDistance = on.clone().sub(kam.position).dot(y.clone().negate()); kam.bokehSize = 36 * UZAK / 10 / s(tarif.bulanik, .08, .05, .3); kam.apertureBlades = 0;
  sahne.traverse(m => { if (m.isMesh) for (const a of Object.keys(m.geometry.attributes)) if (!["position", "normal", "uv"].includes(a)) m.geometry.deleteAttribute(a); });
  return { sahne, kam, nesne, uzaktakiler, zemin: !tarif.havada, cevre, fon: FON[tarif.fon] || FON.orta, hata: sayac.hata, parca: sayac.n };
}

// Arkadaki ışıltı ve mumlar: ışın izlemede kumlanır, bu yüzden merceğin N noktasından çizilip toplanır; öndeki nesneler siyah örtü olur
function uzakGecis(gl, { kam, nesne, uzaktakiler, zemin }, en, boy, N = 220) {
  const sahne = new T.Scene(), siyah = new T.MeshBasicMaterial({ color: 0 }), duz = new Map(), hedef = new T.WebGLRenderTarget(en, boy, { type: T.HalfFloatType, samples: 4 }), top = new T.WebGLRenderTarget(en, boy, { type: T.FloatType, minFilter: T.NearestFilter, magFilter: T.NearestFilter });
  const kopya = (o, f, m = o.matrixWorld) => { const k = new T.Mesh(o.geometry, f); k.matrixAutoUpdate = false; k.matrix.copy(m); sahne.add(k); }, ayna = new T.Matrix4().makeTranslation(0, 0, 2 * ZEMIN).multiply(new T.Matrix4().makeScale(1, 1, -1)); uzaktakiler.updateMatrixWorld(true);
  nesne.traverse(o => o.isMesh && !o.material.transmission && kopya(o, siyah));
  uzaktakiler.traverse(o => { if (!o.isMesh) return; const m = o.material; for (const [g, a] of zemin ? [[1, 0], [.12, 1]] : [[1, 0]]) { const ad = m.uuid + g; if (!duz.has(ad)) duz.set(ad, new T.MeshBasicMaterial({ color: m.emissive.clone().multiplyScalar(m.emissiveIntensity * g), side: T.DoubleSide, toneMapped: false })); kopya(o, duz.get(ad), a ? ayna.clone().multiply(o.matrixWorld) : undefined); } });
  const tq = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ uniforms: { t: { value: hedef.texture }, a: { value: 1 / N } }, vertexShader: "varying vec2 v; void main(){ v = uv; gl_Position = vec4(position.xy, 0., 1.); }", fragmentShader: "uniform sampler2D t; uniform float a; varying vec2 v; void main(){ gl_FragColor = vec4(texture2D(t, v).rgb * a, 1.); }", blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, depthTest: false, depthWrite: false })); tq.frustumCulled = false; const tsahne = new T.Scene(); tsahne.add(tq);
  const k = kam.clone(), sag = V(1, 0, 0).applyQuaternion(kam.quaternion), ust = V(0, 1, 0).applyQuaternion(kam.quaternion), r = kam.bokehSize * .0005, yer = kam.position.clone(), oto = gl.autoClear; gl.setClearColor(0, 1); gl.setRenderTarget(top); gl.clear();
  for (let i = 0; i < N; i++) {                                              // ayçiçeği dizilimi; odak düzlemi sabit kalacak biçimde izdüşümü kaydır
    const u = Math.sqrt((i + .5) / N) * r, a = i * 2.399963, x = u * Math.cos(a), y = u * Math.sin(a); k.position.copy(yer).addScaledVector(sag, x).addScaledVector(ust, y); k.projectionMatrix.copy(kam.projectionMatrix); k.projectionMatrix.elements[8] -= x * kam.projectionMatrix.elements[0] / kam.focusDistance; k.projectionMatrix.elements[9] -= y * kam.projectionMatrix.elements[5] / kam.focusDistance; k.projectionMatrixInverse.copy(k.projectionMatrix).invert(); k.updateMatrixWorld(true);
    gl.autoClear = true; gl.setRenderTarget(hedef); gl.render(sahne, k); gl.autoClear = false; gl.setRenderTarget(top); gl.render(tsahne, k);
  }
  const d = new Float32Array(en * boy * 4); gl.readRenderTargetPixels(top, 0, 0, en, boy, d); gl.setRenderTarget(null); gl.autoClear = oto; gl.setClearColor(0, 0); hedef.dispose(); top.dispose(); return d;
}
// Tek tek parlayan pikselleri (ateş böceği) komşularının ikinci en parlağına indir
function temizle(d, w, h) {
  const L = new Float32Array(w * h); for (let i = 0; i < L.length; i++) L[i] = Math.max(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]);
  for (let j = 1; j < h - 1; j++) for (let i = 1; i < w - 1; i++) { const k = j * w + i; let a = 0, b = 0; for (const n of [k - 1, k + 1, k - w, k + w, k - w - 1, k - w + 1, k + w - 1, k + w + 1]) { const v = L[n]; if (v > a) { b = a; a = v; } else if (v > b) b = v; } if (L[k] > b * 1.15 + .004) { const o = (b * 1.05 + .002) / L[k]; d[k * 4] *= o; d[k * 4 + 1] *= o; d[k * 4 + 2] *= o; } }
  return d;
}

// ---------------------------------------------------------------- fonu ekle, ton eşle (Khronos PBR Neutral), sRGB
const RAMPA = [[0, .0012, .0004, .0004], [.3, .018, .0035, .001], [.6, .09, .026, .004], [1, .24, .08, .014]];
const srgb = Uint8ClampedArray.from({ length: 4097 }, (_, i) => { const x = i / 4096; return 255 * (x <= .0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - .055); });
function bitir(d, w, h, fon, uzak) {
  temizle(d, w, h);
  const cik = new ImageData(w, h), c = cik.data;
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) {
    const X = (i + .5) / w * 8 - 4, Z = 5 - (j + .5) / h * 10, k = ((h - 1 - j) * w + i) * 4, a = Math.min(1, d[k + 3]); let kal = 1, t = 0;
    for (const [x, z, r, g] of fon) { const u = Math.min(1, Math.hypot(X - x, Z - z) / r), v = g * (1 - u * u * u * (u * (u * 6 - 15) + 10)); t += v; } t = Math.min(1, t); let n = 1; while (n < 3 && t > RAMPA[n][0]) n++; const p = RAMPA[n - 1], q = RAMPA[n], f = (t - p[0]) / (q[0] - p[0]); kal = 1 - a;
    let r = d[k] + uzak[k] + kal * (p[1] + (q[1] - p[1]) * f), g = d[k + 1] + uzak[k + 1] + kal * (p[2] + (q[2] - p[2]) * f), b = d[k + 2] + uzak[k + 2] + kal * (p[3] + (q[3] - p[3]) * f); const x = Math.min(r, g, b), o = x < .08 ? x - 6.25 * x * x : .04; r -= o; g -= o; b -= o; const m = Math.max(r, g, b);
    if (m > .76) { const D = .24, y = 1 - D * D / (m + D - .76), e = y / m, s = 1 - 1 / (.15 * (m - y) + 1); r = r * e * (1 - s) + y * s; g = g * e * (1 - s) + y * s; b = b * e * (1 - s) + y * s; }
    const e = ((i * 73 ^ j * 151) & 15) / 15 - .5, l = (j * w + i) * 4; c[l] = srgb[r * 4096 | 0 || 0] + e; c[l + 1] = srgb[g * 4096 | 0 || 0] + e; c[l + 2] = srgb[b * 4096 | 0 || 0] + e; c[l + 3] = 255;
  }
  return cik;
}

/** Tarifi çizer → {tuval, hata, parca}. sure (ms) dolunca, en az `enaz` örnek varsa elindekiyle bitirir; dört katını aşarsa {code: "yavas"}. */
export async function ciz(tarif, { en = 1200, ornek = 300, tohum = 7, signal, ilerleme, arada = 0, sure = 1e9, enaz = 40 } = {}) {
  const boy = en * 5 / 4, kurulu = sahneKur(tarif, tohum), { sahne, kam, fon, hata, parca: adet } = kurulu, gl = new T.WebGLRenderer({ antialias: false, alpha: true, powerPreference: "high-performance" }); let iz;
  const tuval = document.createElement("canvas"); tuval.width = en; tuval.height = boy; const c = tuval.getContext("2d");
  try {
    gl.setPixelRatio(1); gl.setSize(en, boy, false); const uzak = uzakGecis(gl, kurulu, en, boy); iz = new WebGLPathTracer(gl); iz.bounces = 7; iz.transmissiveBounces = 8; iz.filteredGlossyFactor = .5; iz.renderToCanvas = false; iz.rasterizeScene = false; iz.renderDelay = 0; iz.minSamples = 0; iz.fadeDuration = 0; const k = en > 700 ? 4 : 1; iz.tiles.set(k, k); iz.setScene(sahne, kam);
    const al = () => { const d = new Float32Array(en * boy * 4); gl.readRenderTargetPixels(iz.target, 0, 0, en, boy, d); return d; }; let son = performance.now();
    const bas = performance.now();
    while (iz.samples < ornek && !(performance.now() - bas > sure && iz.samples >= enaz)) {
      if (performance.now() - bas > sure * 4) throw { code: "yavas" };
      if (signal?.aborted) throw { code: "cancelled" }; if (gl.getContext().isContextLost()) throw { code: "gpu" };
      const t = performance.now(); do iz.renderSample(); while (performance.now() - t < 30 && iz.samples < ornek); gl.getContext().flush(); await new Promise(r => setTimeout(r));
      if (ilerleme && performance.now() - son > 900) { son = performance.now(); if (arada && iz.samples >= 1) c.putImageData(bitir(al(), en, boy, fon, uzak), 0, 0); ilerleme(iz.samples / ornek, tuval); }
    }
    c.putImageData(bitir(al(), en, boy, fon, uzak), 0, 0); return { tuval, hata, parca: adet };
  } finally { iz?._renderQuad?.dispose(); iz?._pathTracer?.dispose(); sahne.traverse(o => { o.geometry?.dispose(); o.material?.dispose?.(); }); kurulu.cevre.dispose(); gl.dispose(); gl.forceContextLoss(); }
}
export const TURLER = [...Object.keys(BICIM), "para", "deste", "grup"], MALZEMELER = Object.keys(MALZEME), cizebilir = () => { const c = document.createElement("canvas").getContext("webgl2"), v = !!c?.getExtension("EXT_color_buffer_float"); c?.getExtension("WEBGL_lose_context")?.loseContext(); return v; };
/** Önizleme ve son çizim ölçüleri; testler küçültebilir. */
export const AYAR = { on: { en: 400, ornek: 70, sure: 40000, enaz: 12 }, son: { en: 1200, ornek: 420, sure: 240000, enaz: 60 } };
