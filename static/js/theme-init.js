// Chargé en <head> (bloquant) : évite le flash de thème. Clair par défaut ; marque aussi la page comme "js".
(function () {
  var d = document.documentElement;
  d.classList.remove("no-js");
  try { var p = d.getAttribute("data-theme-pref"); if (p) localStorage.setItem("indpns-theme", p); var t = p || localStorage.getItem("indpns-theme"); if (t === "system") t = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"; if (t === "dark" || t === "light") d.setAttribute("data-theme", t); } catch (e) {}
})();
