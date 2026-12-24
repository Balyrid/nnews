/* Carousel arka planları (three.js). Bütün kareler tek bir uzun sahnedir: solda konunun nesnesi, ondan çıkan ve bütün
   karelerden geçen bir şerit, sağda şeridi yutan kara delik. Yeni konu = NESNE'ye yeni bir işlev.
   Bir kare 8×10 birimdir; ilk kare x: -24..-16, y: -5..5. En az 4, en çok 6 kare. */
"use strict";
const KARE_W = 1080, KARE_H = 1350, UZAK = 71.5;

const v3 = (x, y, z = 0) => new THREE.Vector3(x, y, z);
const egri = (...p) => new THREE.CatmullRomCurve3(p.map(q => v3(...q)), false, "centripetal");

/* ---------------------------------------------------------------- malzemeler */
function malzemeler() {
  const m = (color, roughness, metalness = 1, o = {}) => new THREE.MeshPhysicalMaterial({ color, roughness, metalness, side: THREE.DoubleSide, ...o });
  const doku = (n, ciz, x, y) => { const c = document.createElement("canvas"); c.width = c.height = n; ciz(c.getContext("2d"), n); const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(x, y); t.anisotropy = 8; return t; };
  const orgu = doku(128, (c, n) => {                         // çapraz çelik örgü
    c.fillStyle = "#222"; c.fillRect(0, 0, n, n); c.lineCap = "butt";
    for (const s of [1, -1]) for (let i = -2; i < 4; i++) for (let k = 0; k < 4; k++) { const o = i * n / 2 + k * 9; c.strokeStyle = `hsl(0 0% ${s > 0 ? 88 - k * 6 : 66 - k * 6}%)`; c.lineWidth = 7; c.beginPath(); c.moveTo(o, s > 0 ? 0 : n); c.lineTo(o + n, s > 0 ? n : 0); c.stroke(); }
  }, 520, 6);
  return { krom: m(0xdfe3e7, .1), celik: m(0x8f959b, .26), koyu: m(0x17191b, .38, .6, { clearcoat: .6, clearcoatRoughness: .2 }),
    turkuaz: m(0x067a92, .3, .75, { clearcoat: .7, clearcoatRoughness: .12 }), altin: m(0xffb43a, .17), altinMat: m(0xf0a02c, .34),
    hortum: m(0xb9bec4, .34, 1, { bumpMap: orgu, bumpScale: .035, map: orgu }),
    yakit: new THREE.MeshBasicMaterial({ color: new THREE.Color(3.4, 1.5, .42) }), eriyik: new THREE.MeshPhysicalMaterial({ color: 0xffa529, metalness: 1, roughness: .12, emissive: 0xff7a10, emissiveIntensity: .35 }) };
}

/* Şeridin havada attığı ilmek: yandan görünen tam bir halka, derinlikte açılır. */
const ilmek = (x, y, r, z0, z1, n = 12) => Array.from({ length: n + 1 }, (_, i) => { const a = Math.PI / 2 - i / n * Math.PI * 2; return [x + Math.cos(a) * r + (i / n - .5) * .9, y + Math.sin(a) * r, z0 + (z1 - z0) * i / n]; });

/* Şerit: yarıçapı yol boyunca değişen tüp; deliğe yaklaşınca incelip uzar. */
function tup(yol, kalin, malzeme, parca = 1400, kenar = 28) {
  const g = new THREE.TubeGeometry(yol, parca, 1, kenar), p = g.attributes.position, m = v3(0, 0);
  for (let i = 0; i <= parca; i++) { yol.getPointAt(i / parca, m); const r = kalin(i / parca); for (let j = 0; j <= kenar; j++) { const k = i * (kenar + 1) + j; p.setXYZ(k, m.x + (p.getX(k) - m.x) * r, m.y + (p.getY(k) - m.y) * r, m.z + (p.getZ(k) - m.z) * r); } }
  g.computeVertexNormals(); return new THREE.Mesh(g, malzeme);
}
const kati = (sekil, derin, pah, m) => { const g = new THREE.ExtrudeGeometry(sekil, { depth: derin, bevelEnabled: true, bevelThickness: pah, bevelSize: pah, bevelSegments: 10, curveSegments: 40 }); g.translate(0, 0, -derin / 2); return new THREE.Mesh(g, m); };
const cizim = f => { const s = new THREE.Shape(); f(s); return s; };

/* ---------------------------------------------------------------- konular
   Her işlev nesneyi kurar ve şunu döndürür: { grup, delik: {x, y, rs, egim} | yok, baslangic: şeridin ilk noktaları, serit, kalinlik } */
const NESNE = {
  pompa(M) {
    const g = new THREE.Group(), ekle = (...x) => g.add(...x);
    // gövde: kabza ve baş tek kalıp, üstünde turkuaz kılıf
    ekle(kati(cizim(s => { s.moveTo(3.1, -.16); s.lineTo(3.1, .34); s.quadraticCurveTo(1.6, .62, .5, .8); s.quadraticCurveTo(-.4, 1.12, -1.05, .98); s.quadraticCurveTo(-1.5, .85, -1.5, .4); s.quadraticCurveTo(-1.5, -.2, -.95, -.28); s.quadraticCurveTo(-.2, -.36, .3, -.04); s.quadraticCurveTo(1.6, .02, 3.1, -.16); }), .5, .17, M.koyu));
    const kilif = kati(cizim(s => { s.moveTo(.62, .86); s.quadraticCurveTo(-.35, 1.2, -1.02, 1.05); s.quadraticCurveTo(-1.5, .92, -1.52, .45); s.lineTo(-.9, .3); s.quadraticCurveTo(-.2, .42, .62, .5); s.closePath(); }), .66, .15, M.turkuaz); ekle(kilif);
    // tetik koruması ve tetik
    ekle(tup(egri([-.85, -.35], [-.75, -.95], [-.2, -1.32], [1.1, -1.34], [2.3, -1.05], [2.85, -.45], [2.95, -.1]), () => .105, M.krom, 200, 20));
    ekle(kati(cizim(s => { s.moveTo(-.35, -.3); s.lineTo(-.08, -.3); s.quadraticCurveTo(.25, -.68, 1.9, -.72); s.lineTo(1.98, -.86); s.quadraticCurveTo(.1, -.94, -.35, -.3); }), .22, .04, M.krom));
    // namlu: bilezikler, yay ve uç
    const namlu = egri([-1.45, .5], [-2.3, .5], [-3.1, .22], [-3.75, -.4], [-4.15, -1.2]);
    ekle(tup(namlu, t => t > .985 ? .235 : .215, M.krom, 240, 40));
    const halka = (t, r, k, m) => { const h = new THREE.Mesh(new THREE.CylinderGeometry(r, r, k, 64, 1), m); h.position.copy(namlu.getPointAt(t)); h.quaternion.setFromUnitVectors(v3(0, 1), namlu.getTangentAt(t)); ekle(h); };
    halka(.012, .43, .2, M.celik); halka(.05, .4, .16, M.krom); halka(.5, .29, .12, M.krom);
    const kare = namlu.computeFrenetFrames(600), yay = []; for (let i = 0; i <= 600; i++) { const t = .08 + .4 * i / 600, a = i / 600 * Math.PI * 2 * 15, k = Math.round(t * 600), p = namlu.getPointAt(t); yay.push([p.x + (kare.normals[k].x * Math.cos(a) + kare.binormals[k].x * Math.sin(a)) * .3, p.y + (kare.normals[k].y * Math.cos(a) + kare.binormals[k].y * Math.sin(a)) * .3, p.z + (kare.normals[k].z * Math.cos(a) + kare.binormals[k].z * Math.sin(a)) * .3]); }
    ekle(tup(egri(...yay), () => .04, M.celik, 1600, 10));
    const ic = new THREE.Mesh(new THREE.CircleGeometry(.17, 40), new THREE.MeshBasicMaterial({ color: new THREE.Color(1.4, .5, .1), side: THREE.DoubleSide })); ic.position.copy(namlu.getPointAt(1)).addScaledVector(namlu.getTangentAt(1), .004); ic.quaternion.setFromUnitVectors(v3(0, 0, 1), namlu.getTangentAt(1)); ekle(ic);
    // kabzanın ucu: döner bağlantı
    for (const [x, r, k, m] of [[3.32, .36, .16, M.krom], [3.5, .29, .3, M.celik], [3.72, .37, .2, M.krom]]) { const c = new THREE.Mesh(new THREE.CylinderGeometry(r, r, k, 6 * 12), m); c.rotation.z = Math.PI / 2 - .03; c.position.set(x, .09, 0); ekle(c); }
    g.scale.setScalar(.82); g.position.set(-19.15, 3.05, 0); g.rotation.set(.12, .34, .05); g.updateMatrixWorld(true);
    const uc = g.localToWorld(v3(-4.17, -1.24)), kuyruk = g.localToWorld(v3(3.75, .09)), d = { x: uc.x - .1, y: uc.y - 1.2, z: uc.z, rs: .285, egim: [.3, -.2] };
    const akis = tup(egri([uc.x + .03, uc.y + .12, uc.z], [uc.x - .03, uc.y - .2, uc.z], [d.x, d.y + .3, uc.z]), t => .036 + .034 * Math.exp(-(((t - .4) / .1) ** 2)), M.yakit, 120, 20);
    return { gruplar: [g, akis], delik: d, isik: 0xff8a3c, serit: M.hortum, kalinlik: .25,
      yol: [[kuyruk.x, kuyruk.y, kuyruk.z], [kuyruk.x + .9, kuyruk.y + .12, kuyruk.z - .2], ...ilmek(-12, 2.2, 1.45, .8, -.9), [-9.3, 1.9, -1.2]] };
  },

  altin(M) {
    const g = new THREE.Group();
    const kulce = (x, y, z, ry, rz = 0) => {
      const b = new THREE.Group(), W = 3.3, D = 1.5, H = .92, s = .3;
      const k = kati(cizim(q => { const w = D / 2, u = w - s, r = .1; q.moveTo(-w + r, 0); q.lineTo(w - r, 0); q.quadraticCurveTo(w, 0, w - .03, r); q.lineTo(u + .04, H - r); q.quadraticCurveTo(u, H, u - r, H); q.lineTo(-u + r, H); q.quadraticCurveTo(-u, H, -u - .04, H - r); q.lineTo(-w + .03, r); q.quadraticCurveTo(-w, 0, -w + r, 0); }), W - .24, .1, M.altin);
      const p = k.geometry.attributes.position; for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) * (1 - .16 * p.getY(i) / H)); k.geometry.computeVertexNormals(); k.rotation.y = Math.PI / 2; b.add(k);
      // üst yüz: çökük damga alanı ve damga
      const c = document.createElement("canvas"); c.width = 1024; c.height = 340; const t = c.getContext("2d"); t.fillStyle = "#fff"; t.fillRect(0, 0, 1024, 340); t.fillStyle = "#000"; t.textAlign = "center"; t.textBaseline = "middle"; t.font = '600 128px "Schibsted Grotesk"'; t.fillText("999,9", 512, 120); t.font = '500 74px "Schibsted Grotesk"'; t.fillText("ALTIN", 512, 238); t.lineWidth = 9; t.strokeStyle = "#000"; t.strokeRect(26, 26, 972, 288);
      const damga = new THREE.CanvasTexture(c); damga.anisotropy = 8;
      const m = M.altinMat.clone(); m.bumpMap = damga; m.bumpScale = .03; const ust = new THREE.Mesh(new THREE.PlaneGeometry(2.3, .74), m); ust.rotation.x = -Math.PI / 2; ust.position.y = H + .102; b.add(ust);
      b.position.set(x, y, z); b.rotation.set(0, ry, rz); g.add(b); };
    kulce(-1.0, 0, .3, .08); kulce(.95, 0, -1.35, .02); kulce(.1, 1.13, -.35, -.34); g.children[1].position.set(2.45, 0, .25);
    g.position.set(-20.6, .55, 0); g.rotation.set(.46, -.3, 0); g.scale.setScalar(.98); g.updateMatrixWorld(true);
    return { gruplar: [g], delik: { x: -20.1, y: 3.3, z: -3, rs: .46, egim: [.26, .16] }, isik: 0xffb45a, isikGucu: 3, serit: M.eriyik, kalinlik: .16,
      yol: [[-18.3, .5, 0], [-16.4, .62, .2], [-14.4, 1.9, 0], [-11.8, 3.3, -.8], [-9.6, 1.8, -1.2]] };
  },
};

/* ---------------------------------------------------------------- ortak gölgelendiriciler */
const EKRAN = "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }";
const DELIK = `
  precision highp float;
  uniform mat4 uInv, uCam; uniform mat3 uDon; uniform vec3 uEye, uYer; uniform float uRs, uT, uGuc; varying vec2 vUv;
  float hash(vec3 p) { p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yxz + 33.33); return fract((p.x + p.y) * p.z); }
  float noise(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
    return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
               mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + 1.), f.x), f.y), f.z); }
  vec4 disk(vec3 p, vec3 v) {
    float r = length(p.xz); if (r < 2.55 || r > 13.) return vec4(0.);
    float a = atan(p.x, -p.z), b = a - 2.1 * pow(r, -1.5) * uT;
    vec3 q = vec3(r * 3.2, cos(b) * 1.7, sin(b) * 1.7);
    float n = noise(q) * .5 + noise(q * vec3(2.7, 2., 2.) + 7.) * .32 + noise(q * vec3(6.5, 4., 4.) + 19.) * .18;
    float body = smoothstep(2.55, 3.1, r) * exp(-max(0., r - 3.1) * .58) * smoothstep(13., 8., r), tel = smoothstep(.3, .78, n);
    float dop = 1. / (1. - .775 * inversesqrt(r) * dot(vec3(cos(a), 0., sin(a)), -normalize(v))), isi = pow(2.9 / r, 1.15) * dop;
    vec3 c = mix(vec3(.75, .10, .015), vec3(1., .42, .09), smoothstep(.25, .75, isi)); c = mix(c, vec3(1., .86, .68), smoothstep(.75, 1.45, isi));
    return vec4(c * body * (.08 + tel * 1.35) * pow(dop, 2.1) * 2.7 * uGuc, clamp(body * (.25 + tel) * 1.1, 0., 1.)); }
  void main() {
    vec4 e = uInv * vec4(vUv * 2. - 1., 1., 1.); vec3 yon = normalize(mat3(uCam) * (e.xyz / e.w)), col = vec3(0.);
    vec3 v = uDon * yon, p = uDon * (uEye - uYer) / uRs; float kalan = 1., hale = 0.; 
    p += v * max(0., -dot(p, v) - 22.); vec3 yan = cross(p, v); float h2 = dot(yan, yan), son = 1.;
    if (h2 < 620.) for (int i = 0; i < 160; i++) {
      float r2 = dot(p, p), r = sqrt(r2); if (r < 1.) break; if (kalan < .02 || (r > 23. && dot(p, v) > 0.)) break;
      float dt = clamp(r * .08, .03, 1.4); vec3 a = -1.5 * h2 * p / (r2 * r2 * r) * smoothstep(620., 200., h2), n = p + (v + a * dt * .5) * dt;
      hale += dt * exp(-abs(r - 2.7) * 2.2);
      if (p.y * n.y < 0.) { vec4 s = disk(mix(p, n, p.y / (p.y - n.y)), v); col += kalan * s.rgb; kalan *= 1. - s.a; }
      v += a * dt; p = n; }
    col += vec3(1., .46, .16) * hale * .005;
    gl_FragColor = vec4(col, 1.); }`;

/* ---------------------------------------------------------------- kurulum: kareleri sırayla çizer, 2B tuvaller döndürür */
async function sahneKur(ad, adet) {
  await document.fonts.load('600 90px "Schibsted Grotesk"', "0Aİ");
  const KAT = 2, W = KARE_W * KAT, H = KARE_H * KAT;            // iki kat büyük çizilip küçültülür: temiz kenar
  const gl = new THREE.WebGLRenderer({ canvas: document.createElement("canvas"), preserveDrawingBuffer: true }); gl.setPixelRatio(1); gl.setSize(W, H, false); gl.autoClear = false;
  const dunya = new THREE.Scene(), kamera = new THREE.PerspectiveCamera(2 * Math.atan(5 / UZAK) * 180 / Math.PI, 6 * KARE_W / KARE_H, 10, 200);
  kamera.position.set(0, 0, UZAK); kamera.updateMatrixWorld();
  { const oda = new THREE.Scene(), kutu = new THREE.BoxGeometry(1, 1, 1);           // stüdyo: büyük üst ışık, iki yan şerit, sıcak dolgu
    for (const [c, i, p, s] of [[0xffffff, 5, [0, 10, 2], [16, .3, 3]], [0xdcebff, 3.2, [-12, 3, 5], [.3, 9, 3]], [0xffffff, 1.7, [7, 5, 11], [7, 2.2, .3]], [0xff9a50, 3, [12, -3, 4], [.3, 5, 8]], [0x45c3ce, 2.2, [-5, -10, 3], [12, .3, 2]], [0x30343a, 1, [0, 0, -14], [30, 14, .3]], [0xffffff, .34, [0, 2, 15], [20, 9, .3]]]) {
      const m = new THREE.Mesh(kutu, new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(i) })); m.position.set(...p); m.scale.set(...s); oda.add(m); }
    const pm = new THREE.PMREMGenerator(gl); dunya.environment = pm.fromScene(oda, .015).texture; }
  const M = malzemeler(), n = NESNE[ad](M), son = { x: -27.9 + 8 * adet, y: -2.85, z: 0, rs: .58, egim: [.27, .13] };
  n.gruplar.forEach(g => dunya.add(g));
  // şerit: nesneden çıkar, yazıların arasından geçer, son karede deliğe sarmal çizerek girer
  const sar = [], e = new THREE.Euler(son.egim[0], 0, son.egim[1]);
  for (let i = 0; i <= 26; i++) { const t = i / 26, a = -1 + t * 5.7, r = 4.6 * (1 - t) ** 1.2 + 1.2; sar.push(v3(Math.sin(a) * r, .12 * (1 - t), Math.cos(a) * r).applyEuler(e).add(v3(son.x, son.y, son.z)).toArray()); }
  const yol = egri(...n.yol, ...[[-7.2, -.9, -.8], [-4, -2.15, -.6], [-1, -1.75, -.5], [1.4, -.92, -.4], [4.4, -.88, -.4], [7.2, -1.2, -.6]].filter(p => p[0] < son.x - 12), [son.x - 10.5, -2.2, -.6], [son.x - 8.1, -2.9, .9], ...sar);
  yol.arcLengthDivisions = 3000;
  dunya.add(tup(yol, t => n.kalinlik * (t < .76 ? 1 : Math.max(.03, 1 - ((t - .76) / .19) ** 1.1)), n.serit, 4200, 32));
  for (const d of [n.delik, son].filter(Boolean)) {
    const k = new THREE.Mesh(new THREE.SphereGeometry(d.rs * 2.5, 48, 32), new THREE.MeshBasicMaterial({ colorWrite: false })); k.position.set(d.x, d.y, d.z || 0); k.renderOrder = -1; dunya.add(k);
    const i = new THREE.PointLight(n.isik, n.isikGucu || d.rs * 26, 14, 1.6); i.position.set(d.x, d.y + d.rs * .6, (d.z || 0) + d.rs * 3); dunya.add(i); }
  const gunes = new THREE.DirectionalLight(0xffffff, 1.1); gunes.position.set(-6, 9, 8); dunya.add(gunes);

  const dortgen = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)), duz = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1); dortgen.frustumCulled = false;
  const gec = (uniforms, frag) => new THREE.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms, vertexShader: EKRAN, fragmentShader: frag });
  const hedef = (w, h, o = {}) => new THREE.WebGLRenderTarget(w, h, { type: THREE.HalfFloatType, depthBuffer: false, ...o });
  const ciz = (m, to) => { dortgen.material = m; gl.setRenderTarget(to); gl.render(dortgen, duz); };
  const delikM = gec({ uInv: { value: new THREE.Matrix4() }, uCam: { value: kamera.matrixWorld }, uDon: { value: new THREE.Matrix3() }, uEye: { value: kamera.position }, uYer: { value: v3(0, 0) }, uRs: { value: 1 }, uT: { value: 3.4 }, uGuc: { value: 1 } }, DELIK);
  const kopyaM = gec({ t: { value: null } }, "uniform sampler2D t; varying vec2 vUv; void main() { gl_FragColor = texture2D(t, vUv); }");
  const parlakM = gec({ t: { value: null }, px: { value: new THREE.Vector2() }, esik: { value: 1 } }, `uniform sampler2D t; uniform vec2 px; uniform float esik; varying vec2 vUv;
    vec3 g(vec2 o) { vec3 c = min(texture2D(t, vUv + o * px).rgb, 10.); float l = max(c.r, max(c.g, c.b)); return c * max(0., l - esik) / max(l, 1e-3); }
    void main() { gl_FragColor = vec4((g(vec2(-1.)) + g(vec2(1., -1.)) + g(vec2(-1., 1.)) + g(vec2(1.))) * .25, 1.); }`);
  const bulanM = gec({ t: { value: null }, px: { value: new THREE.Vector2() } }, `uniform sampler2D t; uniform vec2 px; varying vec2 vUv;
    void main() { vec2 a = px * 1.385, b = px * 3.231; gl_FragColor = vec4(texture2D(t, vUv).rgb * .227 + (texture2D(t, vUv + a).rgb + texture2D(t, vUv - a).rgb) * .316 + (texture2D(t, vUv + b).rgb + texture2D(t, vUv - b).rgb) * .0703, 1.); }`);
  const sonM = gec({ t: { value: null }, g0: { value: null }, g1: { value: null }, g2: { value: null }, g3: { value: null } }, `uniform sampler2D t, g0, g1, g2, g3; varying vec2 vUv;
    void main() { vec3 c = texture2D(t, vUv).rgb + texture2D(g0, vUv).rgb * .22 + texture2D(g1, vUv).rgb * .22 + texture2D(g2, vUv).rgb * .24 + texture2D(g3, vUv).rgb * .26;
      c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14); c = pow(clamp(c, 0., 1.), vec3(1. / 2.2)); gl_FragColor = vec4(c + (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 180., 1.); }`);
  // Parlama kareler arasında kopmasın diye her kare iki yanından pay ile çizilir, sonra kırpılır
  const PAY = 160 * KAT, GW = W + PAY * 2, delikRT = hedef(GW / 2, H / 2), tamRT = hedef(GW, H, { depthBuffer: true, samples: 4 }), isilti = [2, 3, 4, 5].map(i => [hedef(GW >> i, H >> i), hedef(GW >> i, H >> i)]);
  gl.setSize(GW, H, false);

  return Array.from({ length: adet }, (_, i) => {
    kamera.setViewOffset(6 * W, H, i * W - PAY, 0, GW, H); kamera.updateProjectionMatrix();
    const d = i < adet / 2 && n.delik ? n.delik : son, u = delikM.uniforms;
    u.uInv.value.copy(kamera.projectionMatrixInverse); u.uYer.value.set(d.x, d.y, d.z || 0); u.uRs.value = d.rs;
    u.uDon.value.setFromMatrix4(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(d.egim[0], 0, d.egim[1])).transpose());
    ciz(delikM, delikRT); kopyaM.uniforms.t.value = delikRT.texture; ciz(kopyaM, tamRT); gl.clearDepth(); gl.render(dunya, kamera);
    isilti.forEach(([a, b], k) => { const kaynak = k ? isilti[k - 1][0] : tamRT;
      parlakM.uniforms.t.value = kaynak.texture; parlakM.uniforms.px.value.set(1 / kaynak.width, 1 / kaynak.height); parlakM.uniforms.esik.value = k ? 0 : 1.15; ciz(parlakM, a);
      for (const [x, y, yon] of [[a, b, [1 / a.width, 0]], [b, a, [0, 1 / a.height]]]) { bulanM.uniforms.t.value = x.texture; bulanM.uniforms.px.value.set(...yon); ciz(bulanM, y); }
      sonM.uniforms[`g${k}`].value = a.texture; });
    sonM.uniforms.t.value = tamRT.texture; ciz(sonM, null);
    const c = document.createElement("canvas"); c.width = KARE_W; c.height = KARE_H; const x = c.getContext("2d"); x.imageSmoothingQuality = "high"; x.drawImage(gl.domElement, PAY, 0, W, H, 0, 0, KARE_W, KARE_H); return c;
  });
}
