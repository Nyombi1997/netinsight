# Feu vert de production à obtenir séparément

## Bloquants avant déploiement

- [ ] Faire relire les fichiers modifiés et non suivis, intégrer les ressources compilées, migrations, verrous et scripts dans la révision autorisée.
- [ ] Refaire une construction propre avec des dépôts approuvés, contrôler les versions, les vulnérabilités et les secrets dans les couches et l’historique Git.
- [ ] Exécuter les tests locaux, relire les migrations et répéter montée et retour sur une base fictive correspondant à la version installée.
- [ ] Confirmer la sauvegarde restaurable, l’espace disque, le délai d’indisponibilité et la conservation des écritures postérieures au dump.
- [ ] Vérifier les droits minimaux de la base du portail, distincte de NetBox, les volumes, les réseaux et la disponibilité de Compose avec `--wait`.
- [ ] Contrôler les valeurs sur place. Production impose DEBUG faux, DEMO_MODE faux, APP_ENV production. Confirmer SYNC_ENABLED faux et CONFIG_READER_MODE disabled.
- [ ] Vérifier les hôtes autorisés, dont celui du tunnel. Conserver le port 8090 sur la boucle locale. Ne jamais afficher le rendu Compose.
- [ ] Après demande explicite, simuler avec `./scripts/deploy.sh --dry-run`, examiner les écarts Compose et obtenir la validation réseau. Déployer exclusivement avec le même script après accord.

## Reprise et confirmation 0.3.2.1

- [ ] Exécuter `python3 scripts/tests/deploy.py` hors ligne. Conserver les points existants et vérifier le dernier état stable.
- [ ] Si HEAD reste à `aee6204`, utiliser la procédure normale. Réserver `--resume` à HEAD déjà à la cible après examen du schéma, de l’image et de la [procédure de reprise](deployment.md).
- [ ] Vérifier le nouveau point privé, les tags Git et Docker, la copie d’environnement, l’archive lisible et le plan de migration.
- [ ] Exiger la confirmation 10/10 après vérification indépendante du marqueur, de HEAD, de l’image active, des deux sondes Docker, de PostgreSQL, des migrations et des quatre réponses HTTP.

## Avant exposition HTTPS

- [ ] Installer le certificat sur le proxy habilité. Limiter les connexions directes et écraser les en-têtes transmis par le client.
- [ ] Renseigner TRUSTED_PROXY_IPS avec les adresses exactes observées par Django. Vérifier les effets du NAT. Régler AUDIT_TRUSTED_PROXY_COUNT au nombre de relais maîtrisés.
- [ ] Activer PORTAL_HTTPS seulement sur une desserte HTTPS opérationnelle. Déclarer les origines CSRF nécessaires avec schéma et sans joker. Tester les cookies, la déconnexion et les deux modes de connexion prévus. Le tunnel HTTP ne transportera plus les cookies Secure.
- [ ] Arbitrer la redirection au proxy puis HSTS après validation. Vérifier la limitation de débit sur IP partagée, la supervision des échecs et la protection des journaux.
- [ ] Vérifier les comptes de chaque profil, les restrictions par site et région, le refus des URL directes, les exports et les appels JSON.

## Raccordement progressif sur autorisation distincte

1. Valider les schémas des API, la portée en lecture seule, TLS et les délais. Garder les jetons hors du web.
2. Vérifier le chemin du dépôt existant, sa référence et les droits de lecture de l’UID 10001. Ne modifier aucun fichier Oxidized. Vérifier les montages en lecture seule.
3. Simuler la synchronisation source par source. Comparer inventaire, correspondances, retraits, renommages, dernières tentatives et réussites. Examiner les anomalies avant import manuel.
4. Vérifier que les sondes web restent disponibles si une source est indisponible. Autoriser ensuite la boucle de dix minutes si les résultats sont acceptables.
5. Qualifier le masquage des syntaxes locales dans un environnement habilité. Ne transférer aucune configuration réelle au poste de développement. Vérifier le secret partagé du lecteur, sa sonde et le cloisonnement réseau avant d’autoriser le mode remote.
6. En cas de doute, garder le contenu désactivé et suivre la procédure de retour arrière de [déploiement](deployment.md).
