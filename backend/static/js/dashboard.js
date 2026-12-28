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

  document.querySelector("[data-granularity]").addEventListener("change", event => {
    if (!event.target.value) return;
    period.value = event.target.value;
    form.requestSubmit();
  });

  async function refresh(manual = false) {
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    if (manual) message.textContent = "Actualisation…";
    try {
      const response = await NI.poll(button.dataset.url + location.search, manual);
      if (!response) return;
      const data = await response.json();
      const position = [scrollX,scrollY];
      for (const target of document.querySelectorAll("[data-panel]")) {
        const markup = data.panels[target.dataset.panel];
        if (!markup) continue;
        const expanded = Array.from(target.querySelectorAll("details"), node => node.open);
        const focused = Array.from(target.querySelectorAll("a,summary")).indexOf(document.activeElement);
        target.innerHTML = markup;
        target.querySelectorAll("details").forEach((node, i) => { node.open = !!expanded[i]; });
        if (focused >= 0) target.querySelectorAll("a,summary")[focused]?.focus({preventScroll:true});
      }
      for (const [id, spec] of Object.entries(data.specs)) {
        const canvas = document.querySelector('canvas[data-chart="' + CSS.escape(id) + '"]');
        if (JSON.stringify(canvas?._spec) !== JSON.stringify(spec)) window.NI.renderChart(id, spec);
      }
      window.scrollTo(...position);
      message.className = "sr-only";
      message.textContent = "Indicateurs actualisés";
      button.title = "Indicateurs actualisés à " + new Date().toLocaleTimeString("fr-FR");
    } catch {
      const state = document.querySelector("[data-supervision]");
      if (state) state.textContent = "Connexion interrompue";
      message.className = "text-danger text-sm";
      message.textContent = "Actualisation impossible. Les dernières données restent affichées.";
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    }
  }
  button.addEventListener("click", () => refresh(true));
  NI.every("dashboard", () => refresh(message.classList.contains("text-danger")));
  NI.every("latest", async () => {
    const target = document.querySelector('[data-panel="latest"]');
    if (!target || target.matches(":focus-within") || button.disabled) return;
    try {
      const response = await NI.poll(button.dataset.latest + location.search);
      if (!response) return;
      const data = await response.json();
      const doc = new DOMParser().parseFromString(data.panels.latest, "text/html");
      if (target.isConnected) NI.patch(target, doc.body.firstElementChild);
    } catch {
      message.className = "text-danger text-sm";
      message.textContent = "Connexion interrompue";
    }
  });
})();
