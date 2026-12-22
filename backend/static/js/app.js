// NetInsight by Liquid IT : comportements communs de l'interface (sans dépendance).
(function () {
  "use strict";
  var NI = (window.NI = window.NI || {});
  var sprite = document.body.getAttribute("data-static-icons");

  NI.icon = function (name, cls) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "icon " + (cls || ""));
    svg.setAttribute("aria-hidden", "true");
    var use = document.createElementNS(ns, "use");
    use.setAttribute("href", sprite + "#" + name);
    svg.appendChild(use);
    return svg;
  };

  NI.el = function (tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") node.textContent = attrs[k];
      else if (k === "class") node.className = attrs[k];
      else node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return node;
  };

  NI.fetchJson = function (url) {
    return fetch(url, { headers: { Accept: "application/json", "X-Requested-With": "fetch" }, credentials: "same-origin" })
      .then(function (r) {
        if (r.status === 401 || r.redirected) { window.location.reload(); throw new Error("session"); }
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
  };

  // --- Menus déroulants ---------------------------------------------------
  function closeMenus(except) {
    document.querySelectorAll("[data-menu]").forEach(function (menu) {
      if (menu === except) return;
      var panel = menu.querySelector("[data-menu-panel]");
      var button = menu.querySelector("[data-menu-button]");
      if (panel && !panel.hidden) { panel.hidden = true; button.setAttribute("aria-expanded", "false"); }
    });
  }
  document.querySelectorAll("[data-menu]").forEach(function (menu) {
    var button = menu.querySelector("[data-menu-button]");
    var panel = menu.querySelector("[data-menu-panel]");
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      var open = panel.hidden;
      closeMenus(menu);
      panel.hidden = !open;
      button.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        var first = panel.querySelector("a, button");
        menu.dispatchEvent(new CustomEvent("ni:menu-open"));
        if (first && event.detail === 0) first.focus();
      }
    });
  });
  document.addEventListener("click", function (event) {
    if (!event.target.closest("[data-menu-panel]")) closeMenus(null);
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      var open = document.querySelector("[data-menu-panel]:not([hidden])");
      closeMenus(null);
      if (open) { var b = open.parentNode.querySelector("[data-menu-button]"); if (b) b.focus(); }
    }
  });

  // --- Menu mobile ---------------------------------------------------------
  var mobileToggle = document.querySelector("[data-mobile-toggle]");
  if (mobileToggle) {
    var mobileMenu = document.getElementById("menu-mobile");
    mobileToggle.addEventListener("click", function () {
      mobileMenu.hidden = !mobileMenu.hidden;
      mobileToggle.setAttribute("aria-expanded", mobileMenu.hidden ? "false" : "true");
    });
  }

  // --- Thème ----------------------------------------------------------------
  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var dark = document.documentElement.classList.toggle("dark");
      try { localStorage.setItem("ni-theme", dark ? "dark" : "light"); } catch (e) { /* ignoré */ }
      document.dispatchEvent(new CustomEvent("ni:theme"));
    });
  });

  // --- Notifications ----------------------------------------------------------
  var bell = document.querySelector("[data-notifications-button]");
  if (bell) {
    var countNode = document.querySelector("[data-notifications-count]");
    var listNode = document.querySelector("[data-notifications-list]");
    var loadNotifications = function () {
      NI.fetchJson(bell.getAttribute("data-url")).then(function (data) {
        var total = data.total || 0;
        countNode.textContent = total > 99 ? "99+" : String(total);
        countNode.classList.toggle("hidden", total === 0);
        bell.setAttribute("aria-label", "Notifications (" + total + ")");
        listNode.textContent = "";
        if (!data.items.length) {
          listNode.appendChild(NI.el("p", { class: "px-3 py-6 text-center text-sm text-ink-muted", text: "Aucune notification : aucune anomalie en cours." }));
          return;
        }
        data.items.forEach(function (item) {
          var tone = { danger: "text-danger", warning: "text-warning", info: "text-primary" }[item.tone] || "text-primary";
          listNode.appendChild(NI.el("a", { href: item.url, class: "menu-item items-start" }, [
            NI.el("span", { class: "mt-0.5 " + tone }, [NI.icon(item.icon)]),
            NI.el("span", { class: "min-w-0" }, [
              NI.el("span", { class: "block font-medium", text: item.title }),
              NI.el("span", { class: "block text-xs text-ink-muted dark:text-night-400", text: item.text })
            ]),
            NI.el("span", { class: "ml-auto rounded-full bg-slate-100 px-2 text-xs font-semibold tabular-nums dark:bg-night-800", text: String(item.count) })
          ]));
        });
      }).catch(function () {
        listNode.textContent = "";
        listNode.appendChild(NI.el("p", { class: "px-3 py-4 text-sm text-danger", text: "Notifications indisponibles pour le moment." }));
      });
    };
    loadNotifications();
    setInterval(loadNotifications, 120000);
  }

  // --- Formulaires ------------------------------------------------------------
  document.addEventListener("change", function (event) {
    if (event.target.matches("form[data-autosubmit] select")) event.target.form.requestSubmit();
  });
  document.querySelectorAll("[data-period-select]").forEach(function (select) {
    var custom = select.form && select.form.querySelector("[data-period-custom]");
    select.addEventListener("change", function () {
      if (custom) custom.hidden = select.value !== "perso";
    });
  });
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) event.preventDefault();
    });
  });
  document.querySelectorAll("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("[type=submit]");
      if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); button.classList.add("opacity-70"); }
      var target = document.getElementById(form.getAttribute("data-loading"));
      if (target) target.hidden = false;
    });
  });

  // --- Colonnes visibles des tableaux -----------------------------------------
  document.querySelectorAll("[data-columns]").forEach(function (chooser) {
    var key = "ni-cols-" + chooser.getAttribute("data-columns");
    var tableId = chooser.getAttribute("data-table");
    var hidden = [];
    try { hidden = JSON.parse(localStorage.getItem(key) || "null") || chooser.getAttribute("data-default-hidden").split(",").filter(Boolean); } catch (e) { hidden = []; }
    var apply = function () {
      document.querySelectorAll("#" + tableId + " [data-col]").forEach(function (cell) {
        cell.hidden = hidden.indexOf(cell.getAttribute("data-col")) !== -1;
      });
      chooser.querySelectorAll("input[data-col-toggle]").forEach(function (box) {
        box.checked = hidden.indexOf(box.getAttribute("data-col-toggle")) === -1;
      });
    };
    chooser.querySelectorAll("input[data-col-toggle]").forEach(function (box) {
      box.addEventListener("change", function () {
        var col = box.getAttribute("data-col-toggle");
        hidden = hidden.filter(function (c) { return c !== col; });
        if (!box.checked) hidden.push(col);
        try { localStorage.setItem(key, JSON.stringify(hidden)); } catch (e) { /* ignoré */ }
        apply();
      });
    });
    document.addEventListener("ni:inventory", apply);
    apply();
  });

  const inventory = document.querySelector("[data-inventory]");
  if (inventory) {
    const input = inventory.elements.q;
    const results = document.querySelector("[data-inventory-results]");
    const count = document.querySelector("[data-inventory-count]");
    const csv = document.querySelector("[data-inventory-export]");
    let timer, active;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      if (active) active.abort();
      timer = setTimeout(async () => {
        const operation = new AbortController();
        active = operation;
        const url = new URL(location.pathname, location.origin);
        const params = new URLSearchParams(new FormData(inventory));
        if (new URL(location.href).searchParams.has("par_page")) {
          params.set("par_page", new URL(location.href).searchParams.get("par_page"));
        }
        for (const [key, value] of params) if (value) url.searchParams.append(key, value);
        results.setAttribute("aria-busy", "true");
        count.textContent = "Recherche en cours…";
        try {
          const response = await fetch(url, {signal: operation.signal});
          if (response.redirected) { location.assign(response.url); return; }
          if (!response.ok) throw Error();
          const page = new DOMParser().parseFromString(await response.text(), "text/html");
          if (operation.signal.aborted) return;
          results.replaceChildren(...page.querySelector("[data-inventory-results]").childNodes);
          count.textContent = page.querySelector("[data-inventory-count]").textContent;
          if (csv) {
            const link = page.querySelector("[data-inventory-export]");
            csv.hidden = !link;
            if (link) csv.href = link.href;
          }
          history.replaceState(null, "", url);
          document.dispatchEvent(new Event("ni:inventory"));
        } catch (error) {
          if (!operation.signal.aborted) count.textContent = "Recherche impossible. Réessayez avec le bouton Filtrer.";
        } finally {
          if (active === operation) results.removeAttribute("aria-busy");
        }
      }, 350);
    });
  }

  // --- Copier dans le presse-papiers ------------------------------------------
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (!navigator.clipboard) return;
      navigator.clipboard.writeText(button.getAttribute("data-copy")).then(function () {
        var label = button.getAttribute("aria-label");
        button.setAttribute("aria-label", "Copié");
        setTimeout(function () { button.setAttribute("aria-label", label); }, 1500);
      });
    });
  });
})();

const currentTab = document.querySelector(".device-tabs [aria-current]");
if (currentTab) currentTab.parentElement.scrollLeft = Math.max(0, currentTab.offsetLeft - currentTab.parentElement.offsetLeft - 12);

document.addEventListener("click", async event => {
  const expand = event.target.closest("[data-expand-chart]");
  if (expand && document.fullscreenEnabled) {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await expand.closest(".card").requestFullscreen();
  }
  const row = event.target.closest("[data-change-row]");
  if (row && !event.target.closest("a,button,input") && !window.getSelection().toString())
    row.querySelector("a").click();
});
document.addEventListener("change", event => {
  if (event.target.matches("select[name=par_page]"))
    document.cookie = "ni-size=" + event.target.value + "; Path=/; Max-Age=31536000; SameSite=Lax";
}, true);
function bindCopyButtons() {
 document.querySelectorAll("[data-copy-value]").forEach(cell => {
  if (cell.querySelector("button")) return;
  const value = cell.textContent.trim();
  if (!navigator.clipboard || !value || value === "—") return;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = value;
  button.title = "Copier " + value;
  button.className = "hover:underline";
  button.onclick = async () => {
    try { await navigator.clipboard.writeText(value); button.textContent = "Copié"; }
    catch { button.textContent = "Copie impossible"; }
    setTimeout(() => button.textContent = value, 1300);
  };
  cell.replaceChildren(button);
 });
}
bindCopyButtons();
document.addEventListener("ni:inventory", bindCopyButtons);
document.querySelectorAll(".truncate,.line-clamp-2").forEach(el => {
  if (!el.title) el.title = el.textContent.trim();
});

document.querySelectorAll("[data-filter-chip]").forEach(chip => {
  const field = chip.closest("form").elements.namedItem(chip.dataset.filterChip);
  const option = field?.selectedOptions?.[0];
  if (option?.value && field.name !== "periode") {
    chip.querySelector("span").textContent = option.textContent;
    chip.setAttribute("aria-label", "Retirer " + chip.textContent.trim());
  }
});

// Listes complètes déjà autorisées par le serveur, sans pagination distante.
document.querySelectorAll("table[data-local-table]").forEach(table => {
  const body = table.tBodies[0];
  if (!body || !table.tHead || body.rows.length < 2) return;
  const rows = Array.from(body.rows);
  const collator = new Intl.Collator("fr", {numeric:true, sensitivity:"base"});
  const controls = document.createElement("div");
  controls.className = "flex flex-wrap items-center justify-end gap-2 p-3 text-sm";
  const size = document.createElement("select");
  size.className = "select w-20";
  size.setAttribute("aria-label", "Lignes par page");
  [25,50,100].forEach(n => size.add(new Option(n,n)));
  const saved = document.cookie.match(/(?:^|; )ni-size=(25|50|100)(?:;|$)/);
  size.value = saved?.[1] || "25";
  size.name = "par_page";
  let page = 0;
  const count = document.createElement("span");
  count.setAttribute("aria-live", "polite");
  function button(text, action) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn-secondary btn-sm";
    b.textContent = text;
    b.onclick = action;
    return b;
  }
  const prev = button("Précédente", () => render(page-1));
  const next = button("Suivante", () => render(page+1));
  function render(index) {
    page = index;
    const start = page * Number(size.value);
    const end = Math.min(start + Number(size.value), rows.length);
    rows.forEach((row,i) => row.hidden = i < start || i >= end);
    count.textContent = (start+1) + "–" + end + " sur " + rows.length;
    prev.disabled = !page;
    next.disabled = end === rows.length;
  }
  if (rows.length > 25) {
    controls.append(count,size,prev,next);
    table.parentElement.after(controls);
    size.onchange = () => render(0);
  }
  const headers = Array.from(table.tHead.rows[0].cells);
  headers.forEach((th,i) => {
    const label = th.textContent.trim();
    if (!label || label === "Actions" || th.querySelector("a,button")) return;
    const sort = button(label, () => {
      const desc = th.getAttribute("aria-sort") === "ascending";
      headers.forEach(h => h.removeAttribute("aria-sort"));
      th.setAttribute("aria-sort", desc ? "descending" : "ascending");
      const key = r => (r.cells[i]?.textContent || "").trim().replace(/[\u00A0\u202F]/g,"");
      const keys = new Map(rows.map(r => [r,key(r)]));
      rows.sort((a,b) => (desc ? -1 : 1)*collator.compare(keys.get(a),keys.get(b)));
      body.replaceChildren(...rows);
      render(0);
    });
    sort.className = "hover:underline";
    sort.title = "Trier par " + label;
    th.replaceChildren(sort);
  });
  render(0);
});
