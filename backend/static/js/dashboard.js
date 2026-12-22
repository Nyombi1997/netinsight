// Les panneaux et les graphiques proviennent du même calcul serveur.
(function () {
  "use strict";
  const form = document.querySelector("[data-dashboard-form]");
  if (!form) return;
  const button = form.querySelector("[data-dashboard-refresh]");
  const message = form.querySelector("[data-refresh-message]");
  const toggle = form.querySelector("[data-filters-toggle]");
  const advanced = document.getElementById("advanced");
  const period = form.querySelector("[data-period-select]");

  function expand(open) {
    toggle.setAttribute("aria-expanded", String(open));
    advanced.hidden = !open;
  }
  toggle.addEventListener("click", () => expand(advanced.hidden));
  period.addEventListener("change", () => {
    if (period.value === "perso") expand(true);
    else form.requestSubmit();
  });

  async function refresh() {
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    message.textContent = "Actualisation…";
    try {
      const data = await window.NI.fetchJson(button.dataset.url + window.location.search);
      for (const target of document.querySelectorAll("[data-panel]")) {
        const markup = data.panels[target.dataset.panel];
        if (markup) target.innerHTML = markup;
      }
      for (const [id, spec] of Object.entries(data.specs)) window.NI.renderChart(id, spec);
      message.className = "sr-only";
      message.textContent = "Indicateurs actualisés";
      button.title = "Indicateurs actualisés à " + new Date().toLocaleTimeString("fr-FR");
    } catch {
      message.className = "text-danger text-sm";
      message.textContent = "Actualisation impossible. Les dernières données restent affichées.";
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }
  button.addEventListener("click", refresh);
  setInterval(() => { if (!document.hidden) refresh(); }, 120000);
})();
