// Compilation locale des ressources de NetInsight by Liquid IT.
//
// - CSS : Tailwind (src/app.css -> backend/static/css/app.css, minifié) ;
// - police Inter (woff2 latin et latin-ext) -> backend/static/fonts/ ;
// - Chart.js (UMD minifié) -> backend/static/vendor/ ;
// - icônes Lucide : sprite SVG limité aux icônes réellement utilisées
//   ({% icon "nom" %}, icon="nom", data-icon="nom") -> backend/static/img/icons.svg.
//
// Aucune ressource n'est chargée depuis un CDN à l'exécution.

import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backend = resolve(root, "../backend");
const staticDir = join(backend, "static");
const modules = join(root, "node_modules");

function ensure(dir) { mkdirSync(dir, { recursive: true }); }

function walk(dir, exts, out = []) {
  for (const name of readdirSync(dir)) {
    if (["node_modules", "staticfiles", "var", "__pycache__", "migrations", "vendor"].includes(name)) continue;
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) walk(full, exts, out);
    else if (exts.some((e) => name.endsWith(e))) out.push(full);
  }
  return out;
}

// 1. Polices
ensure(join(staticDir, "fonts"));
for (const file of ["inter-latin-wght-normal.woff2", "inter-latin-ext-wght-normal.woff2"]) {
  copyFileSync(join(modules, "@fontsource-variable/inter/files", file), join(staticDir, "fonts", file));
}
copyFileSync(join(modules, "@fontsource-variable/inter/LICENSE"), join(staticDir, "fonts", "LICENSE-Inter.txt"));

// 2. Chart.js
ensure(join(staticDir, "vendor"));
// La référence à la source map (non distribuée) ferait échouer le
// post-traitement de collectstatic (stockage manifeste de Whitenoise).
writeFileSync(join(staticDir, "vendor", "chart.umd.min.js"),
  readFileSync(join(modules, "chart.js/dist/chart.umd.min.js"), "utf8").replace(/\n?\/\/# sourceMappingURL=\S+\s*$/, "\n"));
copyFileSync(join(modules, "chart.js/LICENSE.md"), join(staticDir, "vendor", "LICENSE-chartjs.md"));

// 3. Sprite Lucide
const patterns = [
  /\{%\s*icon\s+["']([a-z0-9-]+)["']/g,
  /\bicon\s*=\s*["']([a-z0-9-]+)["']/g,
  /data-icon\s*=\s*["']([a-z0-9-]+)["']/g,
  /["']icon["']\s*:\s*["']([a-z0-9-]+)["']/g,
  /\("badge-[a-z]+",\s*"([a-z0-9-]+)"/g,
];
const used = new Set();
for (const file of walk(backend, [".html", ".py", ".js"])) {
  const text = readFileSync(file, "utf8");
  for (const re of patterns) for (const m of text.matchAll(re)) used.add(m[1]);
}
const iconDir = join(modules, "lucide-static/icons");
const missing = [];
const symbols = [];
for (const name of [...used].sort()) {
  let svg;
  try { svg = readFileSync(join(iconDir, `${name}.svg`), "utf8"); } catch { missing.push(name); continue; }
  const inner = svg.replace(/<!--[\s\S]*?-->/g, "").replace(/^[\s\S]*?<svg[^>]*>/, "").replace(/<\/svg>\s*$/, "").trim();
  symbols.push(`<symbol id="${name}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${inner.replace(/\s*\n\s*/g, "")}</symbol>`);
}
if (missing.length) {
  console.error(`Icônes Lucide introuvables : ${missing.join(", ")}`);
  process.exit(1);
}
ensure(join(staticDir, "img"));
writeFileSync(join(staticDir, "img", "icons.svg"),
  `<svg xmlns="http://www.w3.org/2000/svg"><!-- Lucide (ISC) : ${symbols.length} icônes -->${symbols.join("")}</svg>\n`);
copyFileSync(join(modules, "lucide-static/LICENSE"), join(staticDir, "img", "LICENSE-lucide.txt"));

// 4. Tailwind
ensure(join(staticDir, "css"));
execFileSync(join(modules, ".bin/tailwindcss"), [
  "-c", join(root, "tailwind.config.js"),
  "-i", join(root, "src/app.css"),
  "-o", join(staticDir, "css/app.css"),
  "--minify",
], { stdio: "inherit", cwd: root });

console.log(`Ressources compilées : ${symbols.length} icônes Lucide, CSS, Chart.js, police Inter.`);
