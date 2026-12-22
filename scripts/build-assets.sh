#!/usr/bin/env bash
# Compile les ressources graphiques LOCALES de NetInsight (aucun CDN) :
#   - CSS Tailwind minifié     -> backend/static/css/app.css
#   - police Inter (woff2)     -> backend/static/fonts/
#   - Chart.js                 -> backend/static/vendor/chart.umd.min.js
#   - sprite d'icônes Lucide   -> backend/static/img/icons.svg
#
# Usage : ./scripts/build-assets.sh
#
# Nécessite Node.js et npm sur le poste de développement. Les fichiers
# générés sont versionnés : l'image Docker et la production n'ont pas
# besoin de Node.js. Échoue si une icône référencée n'existe pas.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

cd "$PROJECT_ROOT/frontend" || exit 1
command -v npm >/dev/null 2>&1 || die "npm est introuvable : installez Node.js (version 20 ou plus)."

if [ ! -d node_modules ]; then
    info "Installation des dépendances (package-lock.json)"
    npm ci --no-audit --no-fund
fi

info "Compilation des ressources"
npm run --silent build
ok "Ressources compilées dans backend/static/."
