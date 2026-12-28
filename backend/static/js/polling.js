(() => {
  "use strict";
  const NI = window.NI = window.NI || {};
  const seconds = Object.freeze({
    notifications: 15, latest: 15, dashboard: 30, charts: 30, capacities: 30,
    backups: 30, operators: 30, audit: 30, inventory: 60
  });
  const validators = new Map();
  NI.poll = async (url, force = false) => {
    const headers = {"X-NetInsight-Poll": "1"};
    if (!force && validators.has(url)) headers["If-None-Match"] = validators.get(url);
    const response = await fetch(url, {headers, cache: "no-store", redirect: "error",
      signal: AbortSignal.timeout(14000)});
    if (response.status === 304) return null;
    if (!response.ok) throw Error("HTTP " + response.status);
    if (validators.size > 20) validators.clear();
    validators.set(url, response.headers.get("ETag"));
    return response;
  };
  NI.every = (key, task) => {
    let busy = false;
    setInterval(async () => {
      if (document.hidden || busy) return;
      busy = true;
      try { await task(); } finally { busy = false; }
    }, seconds[key] * 1000);
  };
  NI.patch = (target, fresh) => {
    if (!target || !fresh) return;
    const scroll = [...target.querySelectorAll(".table-wrap")].map(el => [el.scrollLeft, el.scrollTop]);
    const expanded = [...target.querySelectorAll("details")].map(el => el.open);
    const tables = [...target.querySelectorAll("[data-local-table]")].map(el => el.localState?.());
    target.replaceChildren(...fresh.childNodes);
    target.querySelectorAll("[data-local-table]").forEach((el,i) => NI.localTable(el, tables[i]));
    target.querySelectorAll(".table-wrap").forEach((el, i) => el.scroll(...(scroll[i] || [0, 0])));
    target.querySelectorAll("details").forEach((el, i) => { if (i < expanded.length) el.open = expanded[i]; });
  };
  // Aucun minuteur de présence. Seuls les événements matériels déclenchent le POST.
  let lastActivity = 0;
  function activity(event) {
    if (!event.isTrusted || document.hidden || Date.now() - lastActivity < 15000) return;
    const token = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (!token || !document.body.dataset.activity) return;
    lastActivity = Date.now();
    fetch(document.body.dataset.activity, {method: "POST", headers: {"X-CSRFToken": token.value},
      redirect: "error", cache: "no-store"}).catch(() => {});
  }
  for (const type of ["keydown", "pointerdown", "wheel", "touchstart"]) {
    document.addEventListener(type, activity, {passive:true});
  }
  const page = document.body.dataset.page;
  const key = ({"devices:list":"inventory", "devices:backups":"backups", "configurations:changes":"latest",
    "audit:operators":"operators", "audit:operator_detail":"operators", "audit:reviews":"audit",
    "audit:journal":"audit", "audit:connections":"audit", "audit:network_connections":"audit",
    "audit:windows":"audit"})[page];
  if (!key) return;
  const main = document.getElementById("contenu");
  const out = document.createElement("span");
  out.setAttribute("role", "status");
  out.className = "text-sm text-danger";
  main.prepend(out);
  NI.every(key, async () => {
    const url = location.pathname + location.search;
    if (main.querySelector("[aria-busy=true], form:focus-within, .table-wrap:focus-within")) return;
    try {
      const response = await NI.poll(url);
      out.textContent = "";
      if (!response) return;
      const fresh = new DOMParser().parseFromString(await response.text(), "text/html").getElementById("contenu");
      if (url !== location.pathname + location.search || main.querySelector(":focus-within, [aria-busy=true]")) {
        validators.delete(url);
        return;
      }
      const x = scrollX, y = scrollY;
      for (const selector of ["[data-inventory-results]", "[data-inventory-count]", "[data-live]"]) {
        const nodes = fresh.querySelectorAll(selector);
        main.querySelectorAll(selector).forEach((el,i) => NI.patch(el, nodes[i]));
      }
      if (key === "inventory") document.dispatchEvent(new Event("ni:inventory"));
      for (const canvas of main.querySelectorAll("canvas[data-chart]")) {
        const id = canvas.dataset.chart;
        const spec = fresh.querySelector("#spec-" + CSS.escape(id));
        if (spec && JSON.stringify(canvas._spec) !== JSON.stringify(JSON.parse(spec.textContent))) {
          NI.renderChart(id, JSON.parse(spec.textContent));
        }
      }
      window.scrollTo(x, y);
    } catch {
      validators.delete(url);
      out.textContent = "Connexion interrompue · Dernières données conservées";
    }
  });
})();
