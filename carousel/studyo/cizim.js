// Kareyi 1600×2000 tuvale çizer; önizleme ve indirilen PNG aynı koddan çıkar. Ölçüler markanın paylaşımlarından alındı.
"use strict";
const G = 1600, Y = 2000, SARI = "#FFD747", BEJ = "#E4D6BA", F = "Poppins, sans-serif";
const buyut = s => String(s || "").toLocaleUpperCase("tr");
const taban = (ust, satir, boy) => ust + (satir - 1.4 * boy) / 2 + 1.05 * boy;      // CSS satır kutusundaki Poppins taban çizgisi
const satirlar = (c, metin, en) => String(metin || "").split("\n").flatMap(s => {
  const cik = []; let a = "";
  for (const k of s.split(" ")) { const b = a ? a + " " + k : k; if (a && c.measureText(b).width > en) { cik.push(a); a = k; } else a = b; }
  return [...cik, a];
});
// Döndürdüğü liste: yerleşim uyarıları
function kareCiz(c, kare, kapak, gorsel, logo, adres) {
  const uyari = [], yaz = (m, x, y, w, boy, renk) => { c.font = `${w} ${boy}px ${F}`; c.fillStyle = renk; c.fillText(m, x, y); };
  c.save(); c.scale(c.canvas.width / G, c.canvas.height / Y); c.textBaseline = "alphabetic"; c.fillStyle = "#020001"; c.fillRect(0, 0, G, Y);
  c.imageSmoothingQuality = "high"; if (gorsel) c.drawImage(gorsel, 0, 0, G, Y);
  const g = c.createLinearGradient(0, 0, 0, Y); g.addColorStop(.7, "rgb(2 0 1 / 0)"); g.addColorStop(.86, "rgb(2 0 1 / .55)"); g.addColorStop(.93, "rgb(2 0 1 / .88)"); c.fillStyle = g; c.fillRect(0, 0, G, Y);
  if (kapak) {
    const dev = buyut(kare.dev); let b = 293; c.font = `700 ${b}px ${F}`; let en = c.measureText(dev).width; if (en > 1376) { b *= 1376 / en; en = 1376; }
    yaz(dev, 112, taban(378 - b * .852, b, b), 700, b, SARI);
    const sira = (kare.sira || []).filter(Boolean); let s = 72, W = Math.max(en - b * .06, 1000), t; const olc = () => { c.font = `300 ${s}px ${F}`; t = sira.map(x => c.measureText(x).width); return t.reduce((a, x) => a + x, 0) + (sira.length - 1) * (8 + s); };
    const gerek = olc(); if (gerek > W) W = Math.min(gerek, 1376); while (s > 40 && olc() > 1377) s -= 2;
    const bos = sira.length > 1 ? (W - t.reduce((a, x) => a + x, 0) - 8 * (sira.length - 1)) / (2 * (sira.length - 1)) : 0; let x = 112;
    sira.forEach((m, i) => { yaz(m, x, taban(418, 108, s), 300, s, "#fff"); x += t[i] + bos; if (i < sira.length - 1) { c.fillStyle = SARI; c.fillRect(x, 446, 8, 52); x += 8 + bos; } });
    const [a, z] = kare.ara || []; yaz(a || "", 112, taban(614, 74, 46), 300, 46, BEJ); c.font = `500 74px ${F}`; const v = satirlar(c, z, 1376); v.forEach((m, i) => yaz(m, 112, taban(688, 74, 74) + i * 86, 500, 74, BEJ));
    if (v.length > 1) uyari.push("Vurgu satırı ikiye bölündü; kısaltırsanız görselden uzak durur.");
  } else {
    c.fillStyle = "#fff"; c.fillRect(111, 155, 8, 67);
    c.font = `400 100px ${F}`; const h = satirlar(c, kare.baslik, 1326); h.forEach((m, i) => yaz(m, 170, taban(134 + i * 110, 110, 100), 400, 100, SARI));
    const ust = 435 + Math.max(0, h.length - 2) * 110; c.font = `300 57px ${F}`; const p = satirlar(c, kare.metin, 1328); p.forEach((m, i) => yaz(m, 168, taban(ust + i * 67.5, 67.5, 57), 300, 57, "#fff"));
    if (ust + p.length * 67.5 > 760) uyari.push("Metin görselin üstüne iniyor; kısaltın.");
  }
  yaz(adres, 111, taban(1860, 40, 27), 500, 27, "#fff"); if (logo) c.drawImage(logo, 1074, 1770, 422, 126);
  c.restore(); return uyari;
}
// ---- Kaynakta geçmeyen sayılar (app/artifact/carousel.py ile aynı kural)
function sayilar(metin) {
  const m = new Map();
  for (const t of String(metin).match(/\d+(?:[.,]\d+)*/g) || []) {
    const v = /^\d{1,3}(\.\d{3})+(,\d+)?$/.test(t) ? t.replaceAll(".", "").replace(",", ".") : t.replaceAll(",", ".");
    if (v.split(".").length > 2) v.split(".").forEach(p => m.set(String(+p), p)); else m.set(String(+v), t);
  }
  return m;
}
function eksikSayilar(metin, haberler) {
  const var_ = new Set(sayilar((haberler || []).map(h => h.baslik + "\n" + h.ozet).join("\n")).keys());
  for (const h of haberler || []) { const [y, , d] = String(h.zaman).slice(0, 10).split("-"); var_.add(y).add(String(+d)); }
  return [...sayilar(metin)].filter(([v]) => !var_.has(v)).map(([, t]) => t);
}
// ---- Sıkıştırmasız zip
const CRC = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
function zip(dosyalar) {                       // [{ad, veri: Uint8Array}]
  const parca = [], merkez = []; let yer = 0;
  for (const { ad, veri } of dosyalar) {
    let k = 0xFFFFFFFF; for (const b of veri) k = CRC[(k ^ b) & 255] ^ (k >>> 8); k = (k ^ 0xFFFFFFFF) >>> 0;
    const n = new TextEncoder().encode(ad), bas = (imza, uzun, ek) => { const v = new DataView(new ArrayBuffer(uzun)); v.setUint32(0, imza, true); ek(v); return new Uint8Array(v.buffer); };
    const ortak = (v, o) => { v.setUint16(o, 20, true); v.setUint16(o + 2, 0x800, true); v.setUint16(o + 8, 0x21, true); v.setUint32(o + 10, k, true); v.setUint32(o + 14, veri.length, true); v.setUint32(o + 18, veri.length, true); v.setUint16(o + 22, n.length, true); };
    const y = yer; parca.push(bas(0x04034b50, 30, v => ortak(v, 4)), n, veri); yer += 30 + n.length + veri.length;
    merkez.push(bas(0x02014b50, 46, v => { v.setUint16(4, 20, true); ortak(v, 6); v.setUint32(42, y, true); }), n);
  }
  const m = merkez.reduce((a, b) => a + b.length, 0), son = new DataView(new ArrayBuffer(22)); son.setUint32(0, 0x06054b50, true); son.setUint16(8, dosyalar.length, true); son.setUint16(10, dosyalar.length, true); son.setUint32(12, m, true); son.setUint32(16, yer, true);
  return new Blob([...parca, ...merkez, son.buffer], { type: "application/zip" });
}
