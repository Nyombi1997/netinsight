// Thème clair / sombre appliqué avant l'affichage (évite le clignotement).
(function () {
  try {
    var stored = localStorage.getItem("ni-theme");
    var dark = stored ? stored === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    if (dark) document.documentElement.classList.add("dark");
  } catch (e) { /* stockage indisponible : thème clair */ }
})();
