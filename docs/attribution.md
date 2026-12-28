# Dernier commit équipement et attribution

Le service de synchronisation lit les versions accessibles avec le lecteur Git borné.
Le registre `audit.headers.PARSERS` associe une source à un critère matériel et à un
parseur. Junos et Cisco IOS / IOS-XE sont pris en charge. La plateforme Junos, le modèle Oxidized
junos ou juniper, ou un constructeur Juniper en l’absence de ces deux indications
permettent l’analyse. Les autres systèmes attendent des exemples vérifiés.

Pour Cisco, l’en-tête est `! Last configuration change at HH:MM:SS FUSEAU Jjj Mmm JJ AAAA by identifiant`,
précédé seulement de commentaires `!`. Le nom du fuseau étant libre, son décalage
vient de la ligne `clock timezone` ; un nom inconnu ou défini deux fois est refusé.
IOS met cette date à jour à la sortie du mode configuration, parfois sans changement réel.
Une ligne sans auteur ne donne aucune attribution. IOS-XR et NX-OS, au format
différent, attendent des exemples vérifiés.

Pour Junos, l’en-tête doit respecter exactement
`## Last commit: AAAA-MM-JJ HH:MM:SS FUSEAU by identifiant`, avec un fuseau
UTC, GMT, WAT ou CAT, converti en UTC. Seuls des lignes vides et les commentaires
`#` ajoutés par Oxidized (matériel, licences) peuvent le précéder, dans la
limite de 64 Ko. Toute autre ligne arrête la recherche. Après une mise à jour,
`backfill_attributions` complète les observations auparavant illisibles.
L’identifiant ASCII commence par une lettre. Une adresse doit passer le validateur
Django. Le parseur ignore tout le reste, y compris les comptes configurés,
les descriptions et les bannières. Un export qui préfixe l’en-tête autrement sera ignoré.
Ce texte indique ce que déclare l’équipement. Son authenticité cryptographique
ne peut pas être établie.

| Situation | Décision |
|---|---|
| Première version avec en-tête valide | Dernier commit identifié, sans historique antérieur |
| Date nouvelle après la collecte précédente et au plus tard à la détection | Dernier commit identifié, y compris si le compte est inchangé |
| Même date et même compte | Observation conservée sans nouvelle attribution Junos |
| En-tête absent ou invalide | Aucune attribution Junos |
| Date future, antérieure à 1970, ordre incohérent, historique ambigu, compte partagé reconnu ou compte sans titulaire | À vérifier, aucune nouvelle personne associée |
| Session ou commande d’un compte unique | Corrélé selon les règles des journaux |
| Corrélation automatique contradictoire | Conflit, conservation de la preuve concurrente |
| Validation manuelle ou preuve confirmée | Décision préservée, désaccord visible dans les détails |
| Aucune source disponible | Source indisponible |

La comparaison suit `previous_version` sur le même équipement et le même
fichier ou son chemin précédent lors d’un renommage. La date de détection
correspond au commit Git Oxidized. Le délai est la différence avec le commit
équipement. Ce délai ne mesure aucune durée de session. Plusieurs interventions
peuvent précéder une seule collecte. L’auteur technique Git, le collecteur,
l’utilisateur du portail, le déclarant et le validateur ne fournissent aucune
preuve de l’identité de l’auteur des lignes.

Le compte normalisé en minuscules est unique dans le parcours d’import.
L’adresse éventuelle sert directement d’identifiant. Le nom suggéré est dérivé
de la partie locale. Dans l’administration Django, une personne habilitée peut
corriger le nom et décocher le champ « suggested ». Aucun compte de connexion
n’est créé. La liste des comptes techniques est heuristique. Pour un compte
partagé connu, enregistrer au préalable un compte réseau sans titulaire.
Les statistiques séparent les observations identifiées des décisions confirmées.
Les filtres de période portent sur les détections, les heures Junos sur les commits.
