# NetInsight by Liquid IT · Système graphique v0.4.0

NetInsight utilise exclusivement le mode clair, sauf nouvelle instruction
explicite. Cette règle permanente couvre aussi les erreurs et l’administration
technique Django. Voir les références du tableau de bord sur
[bureau](captures/v0.4.0/dashboard-clair.png),
[tablette](captures/v0.4.0/tablette-clair.png) et
[mobile](captures/v0.4.0/mobile-clair.png).

Conserver la déclaration HTML de `components/light.html` et
`color-scheme: only light` sur la racine. Le mot-clé `only` empêche aussi
l’assombrissement automatique forcé par Chrome. Le rendu doit fonctionner dès la première
image, même sans JavaScript. Ne pas consulter le thème système.
Les surcharges de `templates/admin/` remplacent le chargement du thème
Django et son sélecteur sans modifier le paquet installé.

## Couleurs

Aligner les utilitaires Tailwind et les graphiques sur les variables de
`frontend/src/app.css`.

| Usage | Clair |
| --- | --- |
| --surface | #FFFFFF |
| --rail | #F7F8FA |
| --subtle | #F9FAFB |
| --hover | #F3F4F6 |
| --selected | #E9EBEF |
| --line | #E5E7EB |
| --rule | #E5E7EB |
| --text | #111827 |
| --heading | #0A0A0B |
| --secondary | #525866 |
| --muted | #525866 |
| --accent | #2455E6 |
| Succès | #15803D |
| Erreur | #C62828 |
| Avertissement | #A16207 |

Réserver le bleu aux actions, au logo, au focus et à la courbe.
Un point d’état accompagne toujours du texte. Les différences ont
un signe et un fond fonctionnel. Exclure reliefs, ombres, dégradés,
bordures colorées décoratives et déplacements au survol.

## Composition et composants

- Inter locale. Texte courant de 14 px, informations secondaires de 12 à
  13 px, titres de page de 28 à 32 px, sections de 18 à 22 px et valeurs
  principales de 30 à 36 px. Conserver la police mono pour les configurations.
- Hériter de `base.html`. Déclarer les routes et leurs droits dans
  `core/navigation.py`. La barre mesure 230 à 250 px ou 68 px en mode
  réduit. Elle devient un volet sous 768 px. La préférence de bureau
  utilise `ni-compact`. Le script `storage-cleanup.js` retire uniquement
  les préférences obsolètes `ni-theme` et `theme` (valeurs Django connues).
- Composer les sections avec `components/page_header.html`, `.card-header`
  et `.card-title`. Une section peut rester ouverte sur le fond de page.
  Espacer de 16 à 24 px les groupes, de 8 à 12 px les contrôles.
- Employer `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.input` et
  `.select`. Rayons de 6 à 8 px. Prévoir un nom accessible pour les
  boutons à icône. Garder le contour de focus et respecter la réduction
  des animations. Les menus sont opaques et se ferment avec Échap.
- Placer `.table` dans `.table-wrap`. Utiliser des entêtes de colonne
  explicites, le tag `sort_th`, les composants `pagination.html` et
  `empty.html`. Le défilement horizontal reste local au tableau.
  Les formulaires de liste GET avec classe `card` restent accessibles
  sans script. Le script commun replie les champs avancés et conserve
  la recherche associée au formulaire.
- Réutiliser `components/chart_card.html` et les données Django
  `json_script`. Prévoir un tableau équivalent et un état vide.
  La courbe principale reste sans remplissage. Les graphiques dans
  `data-analysis` sont créés lors de l’ouverture.
- Conserver les restrictions côté serveur, le masquage avant comparaison
  et les permissions sur chaque lien de détail. Charger les ressources
  locales par le tag `asset` et les icônes Lucide par `icon`.

Voir les [contrôles locaux](development.md#interface-v040).
