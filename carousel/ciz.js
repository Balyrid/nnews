// node carousel/ciz.js carousel/benzin.json CIKTI_KLASORU  -> kare-1.png ... (1080x1350)
// Google Fonts'a erişim yoksa YAZI ortam değişkeni Schibsted Grotesk woff2 klasörünü gösterebilir.
const { chromium } = require("playwright"), fs = require("fs"), path = require("path");
const ARALIK = { "latin-ext": "U+0100-0130,U+0132-02BA,U+1E00-1EFF", latin: "U+0000-00FF,U+0131,U+2000-206F,U+20AC,U+2212" };

async function yerelYazi(p, klasor) {
  const css = Object.entries(ARALIK).map(([n, u]) => `@font-face{font-family:"Schibsted Grotesk";font-weight:400 700;src:url(https://fonts.gstatic.com/${n}.woff2);unicode-range:${u}}`).join("");
  await p.route("https://fonts.googleapis.com/**", r => r.fulfill({ contentType: "text/css", body: css }));
  await p.route("https://fonts.gstatic.com/**", r => {
    const n = path.basename(r.request().url(), ".woff2");
    return r.fulfill({ contentType: "font/woff2", headers: { "access-control-allow-origin": "*" }, body: fs.readFileSync(path.join(klasor, `schibsted-grotesk-${n}-wght-normal.woff2`)) });
  });
}

// Karenin güvenli alanından taşan öğeler: uzun başlık ya da rakam sığmadıysa burada görünür
const tasanlar = () => [...document.querySelectorAll(".k")].map(k => {
  const s = k.getBoundingClientRect();
  return [...k.querySelectorAll(":scope > :not(canvas), :scope > :not(canvas) *")].filter(e => { const r = e.getBoundingClientRect(); return r.right > s.right - 40 || r.left < s.left + 40 || r.bottom > s.bottom - 40 || r.top < s.top + 40; }).map(e => `${e.tagName}: ${e.textContent.slice(0, 30)}`);
});

(async () => {
  const [, , veri, cikti] = process.argv, d = JSON.parse(fs.readFileSync(veri, "utf8")), b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--allow-file-access-from-files"] });
  const p = await b.newPage({ viewport: { width: 6800, height: 1350 } });
  p.on("pageerror", e => console.log("HATA", e.message)); p.on("console", m => m.type() === "error" && console.log("HATA", m.text().slice(0, 600)));
  if (process.env.YAZI) await yerelYazi(p, process.env.YAZI);
  await p.goto("file://" + path.resolve(__dirname, "sablon.html"));
  await p.evaluate(d => ciz(d), d);
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(300);
  const yazi = await p.evaluate(() => document.fonts.size > 0 && document.fonts.check('600 90px "Schibsted Grotesk"')), tasan = await p.evaluate(tasanlar);
  fs.mkdirSync(cikti, { recursive: true });
  const kare = await p.$$(".k");
  for (let i = 0; i < kare.length; i++) await kare[i].screenshot({ path: path.join(cikti, `kare-${i + 1}.png`) });
  console.log(`${kare.length} kare, yazı tipi: ${yazi}, taşan: ${JSON.stringify(tasan)}`);
  await b.close();
})();
