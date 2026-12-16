// Finans Haber Radarı — hafif istemci kodu. Çerez yok; tema tercihi localStorage'da.
(function () {
  "use strict";
  var root = document.documentElement;

  // Tema değiştirici: sistem → (koyu/açık) arasında geçiş
  var btn = document.querySelector("[data-theme-toggle]");
  if (btn) {
    btn.addEventListener("click", function () {
      var current = root.dataset.tema ||
        (window.matchMedia("(prefers-color-scheme: light)").matches ? "gunduz" : "gece");
      var next = current === "gunduz" ? "gece" : "gunduz";
      root.dataset.tema = next;
      try { localStorage.setItem("tema", next); } catch (e) { /* özel mod */ }
    });
  }

  // Hisse arama: /hisse/KOD adresine git
  var form = document.querySelector("[data-ticker-form]");
  if (form) {
    form.addEventListener("submit", function (ev) {
      var kod = (form.elements.kod.value || "").trim().toUpperCase();
      if (/^[A-Z][A-Z0-9]{2,5}$/.test(kod)) { ev.preventDefault(); location.href = "/hisse/" + kod; }
    });
  }

  // "Şu an öne çıkanlar": sayfa açıkken birkaç dakikada bir yenilenir
  var live = document.querySelector("[data-live]");
  if (live) {
    var every = (parseInt(live.dataset.refresh, 10) || 300) * 1000;
    var refresh = function () {
      if (document.hidden) return;
      live.setAttribute("aria-busy", "true");
      fetch("/parca/canli", { headers: { "Accept": "text/html" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
        .then(function (html) {
          var list = live.querySelector("[data-live-list]");
          if (list) list.outerHTML = html;
          var stamp = live.querySelector("[data-live-updated]");
          if (stamp) stamp.textContent = new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
        })
        .catch(function () { /* bir sonraki turda tekrar denenir */ })
        .finally(function () { live.removeAttribute("aria-busy"); });
    };
    setInterval(refresh, every);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(); });
  }
})();
