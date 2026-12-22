/* NetInsight — comparateur et visionneuse de configurations masquées.
 * Le contenu est déjà masqué et échappé côté serveur : ce script ne fait
 * que de la présentation (mode, repli, navigation, recherche, plein écran).
 */
(function () {
  "use strict";

  var STORE = "ni-diff-mode";

  // --- Recherche textuelle (surlignage) -------------------------------------
  function clearMarks(scope) {
    scope.querySelectorAll("mark.diff-hit").forEach(function (m) {
      var parent = m.parentNode;
      parent.replaceChild(document.createTextNode(m.textContent), m);
      parent.normalize();
    });
  }

  function highlight(scope, term) {
    clearMarks(scope);
    var hits = [];
    if (!term) return hits;
    var needle = term.toLowerCase();
    scope.querySelectorAll(".diff-code").forEach(function (cell) {
      var walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (node) {
        var text = node.nodeValue;
        var lower = text.toLowerCase();
        var idx = lower.indexOf(needle);
        if (idx < 0) return;
        var frag = document.createDocumentFragment();
        var pos = 0;
        while (idx >= 0) {
          frag.appendChild(document.createTextNode(text.slice(pos, idx)));
          var mark = document.createElement("mark");
          mark.className = "diff-hit";
          mark.textContent = text.slice(idx, idx + needle.length);
          frag.appendChild(mark);
          hits.push(mark);
          pos = idx + needle.length;
          idx = lower.indexOf(needle, pos);
        }
        frag.appendChild(document.createTextNode(text.slice(pos)));
        node.parentNode.replaceChild(frag, node);
      });
    });
    return hits;
  }

  function debounce(fn, delay) {
    var t;
    return function () {
      var args = arguments;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(null, args); }, delay);
    };
  }

  function bindSearch(input, scopeFn, counter, prev, next, beforeSearch) {
    if (!input) return;
    var hits = [];
    var current = -1;
    function focusHit(i) {
      if (!hits.length) return;
      if (current >= 0 && hits[current]) hits[current].classList.remove("ring-2", "ring-primary");
      current = (i + hits.length) % hits.length;
      hits[current].classList.add("ring-2", "ring-primary");
      hits[current].scrollIntoView({ block: "center", inline: "nearest" });
      if (counter) counter.textContent = (current + 1) + " / " + hits.length;
    }
    var run = debounce(function () {
      var term = input.value.trim();
      if (beforeSearch) beforeSearch(term);
      hits = highlight(scopeFn(), term.length >= 2 ? term : "");
      current = -1;
      if (counter) counter.textContent = term.length >= 2 ? (hits.length ? hits.length + " résultat" + (hits.length > 1 ? "s" : "") : "Aucun résultat") : "";
      if (hits.length) focusHit(0);
    }, 200);
    input.addEventListener("input", run);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); focusHit(current + (e.shiftKey ? -1 : 1)); }
    });
    if (prev) prev.addEventListener("click", function () { focusHit(current - 1); });
    if (next) next.addEventListener("click", function () { focusHit(current + 1); });
  }

  // --- Plein écran ------------------------------------------------------------
  document.querySelectorAll("[data-fullscreen]").forEach(function (btn) {
    var target = document.querySelector(btn.getAttribute("data-fullscreen"));
    if (!target || !target.requestFullscreen) { btn.hidden = true; return; }
    btn.addEventListener("click", function () {
      if (document.fullscreenElement) document.exitFullscreen();
      else target.requestFullscreen().catch(function () {});
    });
  });

  // --- Visionneuse simple -------------------------------------------------------
  var codeTools = document.querySelector("[data-code-tools]");
  if (codeTools) {
    bindSearch(codeTools.querySelector("[data-code-search]"),
      function () { return document.querySelector("[data-code-table]"); },
      codeTools.querySelector("[data-code-count]"),
      codeTools.querySelector("[data-code-prev]"),
      codeTools.querySelector("[data-code-next]"));
  }

  // --- Comparateur -------------------------------------------------------------
  var root = document.querySelector("[data-diff-root]");
  if (!root) return;
  var views = root.querySelectorAll("[data-diff-view]");
  if (!views.length) return;
  var modeButtons = root.querySelectorAll("[data-diff-mode]");
  var foldBox = root.querySelector("[data-diff-fold]");
  var position = root.querySelector("[data-diff-position]");
  var blockIndex = -1;

  function activeView() {
    for (var i = 0; i < views.length; i++) if (!views[i].hidden) return views[i];
    return views[0];
  }

  function setMode(mode) {
    views.forEach(function (v) { v.hidden = v.getAttribute("data-diff-view") !== mode; });
    modeButtons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-diff-mode") === mode)); });
    try { localStorage.setItem(STORE, mode); } catch (e) { /* stockage indisponible */ }
    blockIndex = -1;
    updatePosition();
    var search = root.querySelector("[data-diff-search]");
    if (search && search.value) search.dispatchEvent(new Event("input"));
  }

  function setFold(on) {
    root.classList.toggle("is-folded", on);
    if (foldBox) foldBox.checked = on;
  }

  function blocks() { return activeView().querySelectorAll("[data-block]"); }

  function updatePosition() {
    if (position) position.textContent = (blockIndex >= 0 ? blockIndex + 1 : "—") + " / " + blocks().length;
  }

  function goBlock(delta) {
    var list = blocks();
    if (!list.length) return;
    var prev = list[blockIndex];
    if (prev) prev.classList.remove("diff-current");
    blockIndex = blockIndex < 0 ? (delta > 0 ? 0 : list.length - 1) : (blockIndex + delta + list.length) % list.length;
    var row = list[blockIndex];
    row.classList.add("diff-current");
    row.scrollIntoView({ block: "center" });
    updatePosition();
  }

  modeButtons.forEach(function (b) {
    b.addEventListener("click", function () { setMode(b.getAttribute("data-diff-mode")); });
  });
  if (foldBox) foldBox.addEventListener("change", function () { setFold(foldBox.checked); });
  root.querySelectorAll("[data-fold]").forEach(function (row) {
    row.style.cursor = "pointer";
    row.title = "Afficher toutes les lignes";
    row.addEventListener("click", function () { setFold(false); });
  });
  var prevBtn = root.querySelector("[data-diff-prev]");
  var nextBtn = root.querySelector("[data-diff-next]");
  if (prevBtn) prevBtn.addEventListener("click", function () { goBlock(-1); });
  if (nextBtn) nextBtn.addEventListener("click", function () { goBlock(1); });

  document.addEventListener("keydown", function (e) {
    var tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "select" || tag === "textarea" || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "n" || e.key === "j") { e.preventDefault(); goBlock(1); }
    if (e.key === "p" || e.key === "k") { e.preventDefault(); goBlock(-1); }
  });

  bindSearch(root.querySelector("[data-diff-search]"), activeView,
    root.querySelector("[data-diff-hits]"), null, null,
    function (term) { if (term.length >= 2) setFold(false); });

  var saved = null;
  try { saved = localStorage.getItem(STORE); } catch (e) { saved = null; }
  var narrow = window.matchMedia && window.matchMedia("(max-width: 767px)").matches;
  setMode(saved === "unified" || saved === "split" ? saved : (narrow ? "unified" : "split"));
  setFold(!foldBox || foldBox.checked);
})();
