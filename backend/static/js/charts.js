// Graphiques NetInsight (Chart.js local). Les spécifications sont produites
// côté serveur (json_script) : {type, labels, datasets:[{label, data, tone|tones}],
// horizontal, stacked, links, unit}. Palette validée.
(function () {
  "use strict";
  var NI = (window.NI = window.NI || {});
  var TONES = { primary: "#2455E6", accent: "#BF286A", success: "#16A34A", warning: "#D97706", danger: "#DC2626", neutral: "#94A3B8" };
  var STATUS_TONE = { success: "success", to_verify: "accent", pending: "warning", unreferenced: "primary", failure: "danger", unmonitored: "neutral" };
  var instances = {};

  function tone(name) {
    if (name && name.indexOf("status:") === 0) name = STATUS_TONE[name.slice(7)] || "neutral";
    return TONES[name] || TONES.primary;
  }
  function inks() {
    return { text: "#525866", grid: "#E5E7EB", surface: "#FFFFFF", strong: "#111827" };
  }
  function nf(value) { return new Intl.NumberFormat("fr-FR").format(value); }

  function isEmpty(spec) {
    return !spec.labels.length || spec.datasets.every(function (d) { return d.data.every(function (v) { return !v; }); });
  }

  function build(canvas, spec) {
    var ink = inks();
    var type = canvas.dataset.chart === "changes_per_day" ? "line" : spec.type === "doughnut" ? "doughnut" : (spec.type || "bar");
    var datasets = spec.datasets.map(function (d) {
      var colors = d.tones ? d.tones.map(tone) : tone(d.tone || "primary");
      var base = { label: d.label, data: d.data, backgroundColor: colors, borderColor: type === "line" ? colors : ink.surface };
      if (type === "bar") {
        Object.assign(base, { borderWidth: { top: 0, bottom: 0, left: spec.stacked ? 0 : 0, right: 0 }, borderRadius: 2, borderSkipped: "start", maxBarThickness: 24, categoryPercentage: 0.8, barPercentage: 0.85 });
        if (spec.stacked) Object.assign(base, { borderWidth: 2, borderColor: ink.surface, borderRadius: 0 });
      } else if (type === "doughnut") {
        Object.assign(base, { borderWidth: 2, hoverOffset: 4 });
      } else if (type === "line") {
        Object.assign(base, { borderWidth: 1.7, pointRadius: canvas.dataset.chart === "capacity" && spec.labels.length === 1 ? 4 : 0, pointHoverRadius: 4, tension: 0, fill: false });
      }
      return base;
    });
    var scales = {};
    if (type !== "doughnut") {
      var valueAxis = { beginAtZero: true, stacked: !!spec.stacked, grid: { color: ink.grid, drawTicks: false }, border: { display: false },
        ticks: { color: ink.text, precision: 0, padding: 6, callback: function (v) { return nf(v); } } };
      var catAxis = { stacked: !!spec.stacked, grid: { display: false }, border: { color: ink.grid },
        ticks: { color: ink.text, autoSkip: true, maxRotation: 0, padding: 4,
          callback: function (value) { var l = this.getLabelForValue(value); return l && l.length > 22 ? l.slice(0, 21) + "…" : l; } } };
      if (canvas.dataset.chart === "changes_per_day") {
        catAxis.ticks.maxTicksLimit = canvas.parentElement.clientWidth > 540 ? 8 : 4;
        catAxis.ticks.callback = function (i) {
          var label = this.getLabelForValue(i);
          if (!/^\d{2}\/\d{2}$/.test(label)) return label;
          var parts = label.split("/");
          return Number(parts[0]) + " " + new Date(2000, Number(parts[1])-1, 1).toLocaleString("fr-FR", {month:"short"});
        };
      }
      scales = spec.horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: valueAxis };
    }
    var multi = spec.datasets.length > 1 || type === "doughnut";
    return new window.Chart(canvas, {
      type: type,
      plugins: [{
        id: "outcomeRate",
        afterDraw: function (chart) {
          if (spec.center == null) return;
          var arc = chart.getDatasetMeta(0).data[0];
          if (!arc) return;
          var ctx = chart.ctx;
          ctx.save();
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillStyle = ink.strong;
          ctx.font = '750 ' + Math.min(26, arc.innerRadius / 2.6) + 'px "Inter Variable", sans-serif';
          ctx.fillText(nf(spec.center) + " %", arc.x, arc.y, arc.innerRadius * 1.78);
          ctx.restore();
        }
      }],
      data: { labels: spec.labels, datasets: datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        indexAxis: spec.horizontal ? "y" : "x",
        cutout: type === "doughnut" ? "68%" : undefined,
        interaction: { mode: type === "doughnut" ? "nearest" : "index", intersect: type === "doughnut" },
        plugins: {
          legend: { onClick: spec.center != null ? function () {} : undefined, display: multi && !spec.hideLegend, position: type === "doughnut" ? "right" : "top", align: "start",
            labels: { color: ink.text, boxWidth: 10, boxHeight: 10, usePointStyle: true, pointStyle: "rectRounded", padding: 12 } },
          tooltip: { backgroundColor: "#FFFFFF", borderColor: "#E5E7EB", borderWidth: 1, titleColor: "#0A0A0B", bodyColor: "#111827", padding: 10, cornerRadius: 8,
            callbacks: { label: function (ctx) { var v = ctx.parsed && typeof ctx.parsed === "object" ? (spec.horizontal ? ctx.parsed.x : ctx.parsed.y) : ctx.parsed; return " " + (type === "doughnut" ? ctx.label : ctx.dataset.label) + " : " + nf(v) + (spec.unit ? " " + spec.unit : ""); } } }
        },
        scales: scales,
        onClick: spec.links ? function (_event, elements) {
          if (elements.length && spec.links[elements[0].index]) window.location.href = spec.links[elements[0].index];
        } : undefined,
        onHover: spec.links ? function (event, elements) { event.native.target.style.cursor = elements.length ? "pointer" : "default"; } : undefined
      }
    });
  }

  function renderTable(container, spec) {
    container.textContent = "";
    var table = NI.el("table", { class: "table text-xs" });
    var head = NI.el("tr", {}, [NI.el("th", { text: spec.categoryLabel || "Libellé", scope: "col" })]);
    spec.datasets.forEach(function (d) { head.appendChild(NI.el("th", { class: "num", text: d.label || "Valeur", scope: "col" })); });
    table.appendChild(NI.el("thead", {}, [head]));
    var body = NI.el("tbody");
    spec.labels.forEach(function (label, i) {
      var row = NI.el("tr", {}, [NI.el("td", { text: label })]);
      spec.datasets.forEach(function (d) { row.appendChild(NI.el("td", { class: "num", text: d.data[i] == null ? "Non disponible" : nf(d.data[i]) })); });
      body.appendChild(row);
    });
    table.appendChild(body);
    container.appendChild(NI.el("div", { class: "table-wrap max-h-72 overflow-y-auto" }, [table]));
  }

  NI.renderChart = function (id, spec) {
    var canvas = document.querySelector('canvas[data-chart="' + id + '"]');
    if (!canvas || !window.Chart) return;
    var box = canvas.closest("[data-chart-box]");
    var empty = box && box.querySelector("[data-chart-empty]");
    var tableBox = document.querySelector('[data-chart-table="' + id + '"]');
    canvas._spec = spec;
    if (instances[id]) { instances[id].destroy(); delete instances[id]; }
    if (canvas.closest("details:not([open])")) return;
    var noData = id === "capacity" ? !spec.datasets.some(d => d.data.some(v => v != null)) : isEmpty(spec);
    var legend = box && box.querySelector("[data-outcome-legend]");
    if (legend) {
      legend.replaceChildren();
      var series = spec.datasets[0];
      var total = series.data.reduce(function (sum, value) { return sum + value; }, 0);
      if (total) series.data.forEach(function (value, i) {
        var item = NI.el("div", {}, [
          NI.el("strong", {text: nf(value) + " " + spec.labels[i].toLowerCase()}),
          NI.el("span", {text: "(" + (100 * value / total).toLocaleString("fr-FR", {maximumFractionDigits:2}) + " %)"})
        ]);
        item.style.setProperty("--swatch", tone(series.tones[i]));
        legend.appendChild(item);
      });
    }
    canvas.hidden = noData;
    if (empty) {
      empty.dataset.message ||= empty.textContent.trim();
      empty.textContent = spec.unavailable ? "Indisponible" : empty.dataset.message;
      empty.hidden = !noData;
    }
    if (!noData) instances[id] = build(canvas, spec);
    if (tableBox) renderTable(tableBox, spec);
  };

  NI.renderAllCharts = function () {
    document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
      var id = canvas.getAttribute("data-chart");
      var source = document.getElementById(canvas.getAttribute("data-spec") || "spec-" + id);
      var spec = canvas._spec || (source ? JSON.parse(source.textContent) : null);
      if (spec) NI.renderChart(id, spec);
    });
  };

  document.querySelectorAll("[data-chart-table-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var box = document.querySelector('[data-chart-table="' + button.getAttribute("data-chart-table-toggle") + '"]');
      if (!box) return;
      box.hidden = !box.hidden;
      button.setAttribute("aria-pressed", box.hidden ? "false" : "true");
    });
  });

  if (window.Chart) {
    window.Chart.defaults.font.family = '"Inter Variable", Inter, system-ui, sans-serif';
    window.Chart.defaults.font.size = 12;
  }
  document.querySelectorAll("[data-analysis]").forEach(section => {
    section.addEventListener("toggle", () => {
      if (!section.open) return;
      section.querySelectorAll("canvas[data-chart]").forEach(canvas => {
        if (canvas._spec) NI.renderChart(canvas.dataset.chart, canvas._spec);
      });
    });
  });
  NI.renderAllCharts();
})();
