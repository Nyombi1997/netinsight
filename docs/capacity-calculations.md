# Calcul des capacités

Le stockage utilise des bps entiers. K, M, G et T multiplient respectivement par 10³, 10⁶, 10⁹ et 10¹². La conversion accepte virgule et point, refuse les fractions de bit et les dépassements de bigint. Les calculs de variation utilisent des entiers et Decimal. Le navigateur reçoit une série destinée au tracé.

Un point conserve entrée, sortie, méthode, CIR et PIR explicites. Le maximum est le PIR s’il est connu, sinon la valeur configurée du mécanisme simple. L’allocation retenue pour un service est la référence validée. La vitesse physique et le contrat, saisis séparément, ne remplissent jamais une valeur manquante. Un CIR seul ne prouve pas une garantie contractuelle. EIR, garantie effective et trafic restent inconnus sans preuve.

La référence symétrique exige deux valeurs égales. Une référence directionnelle est choisie manuellement. Le sens de téléchargement chez le client n’est pas déduit. Les associations ambiguës, membres, secours, infrastructures internes et points hors service ne contribuent pas au stock confirmé. L’identifiant global du service est la clé de consolidation. Une erreur humaine attribuant deux identifiants distincts au même service reste possible.

Le stock à une date retient le dernier point accessible par clé avant la borne exclusive, puis applique le périmètre. Le stock initial précède la première journée. La courbe fonctionne par intervalles de validité jusqu’au point suivant, y compris si le service a quitté la région. Les périodes sans observation intermédiaire ne sont pas toutes matérialisées. Les dates techniques sont stockées en UTC et présentées à Kinshasa.

- Ajouté = activations + augmentations + réactivations.
- Retiré = diminutions + suppressions confirmées.
- Net = ajouté − retiré.
- Couverture = références confirmées / (références confirmées + observations à vérifier). Les suppressions confirmées en sont exclues. Les versions non interprétées et les politiques inutilisées sont signalées au niveau du parc. Cette couverture mesure les observations détectées, pas la totalité du parc réel.

Le premier état n’est pas une activation. Une absence sans résiliation validée interrompt la confirmation. Une suspension ne retire aucun débit des flux. La réactivation augmente le cumul des ajouts. Une migration à débit constant vaut zéro. Changements de couverture, corrections et sorties de périmètre expliquent les écarts éventuels entre stock final et stock initial augmenté du net. Sans dénominateur, aucun pourcentage n’est affiché.

| Cas fictif | Initial en Mbps | Final en Mbps | Flux en Mbps |
| --- | ---: | ---: | ---: |
| A | 100 | 200 | +100 |
| B | 500 | 300 | −200 |
| C | absent | 1 000 | +1 000 |
| D | 100 | résilié | −100 |
| E | 200 | 500 | +300 |
| Total | 900 | 2 000 | +1 100 |

Les tests vérifient 400 Mbps de hausses, 200 Mbps de baisses, 1 000 Mbps d’activations et 100 Mbps de suppressions. Les 1 400 Mbps ajoutés et 300 Mbps retirés expliquent toute la variation de ce scénario.

## Réconciliation v0.5.0

La réactivation correspond au retour d’un service suspendu. Elle apparaît dans les ajouts bruts avec une ligne séparée dans la réconciliation. Les nouveaux engagements commerciaux retenus par ce calcul regroupent uniquement activations et hausses. Après une résiliation confirmée, un nouveau rattachement actif constitue une activation. Après une perte de limite, le retour d’une information fiable corrige la couverture.

Chaque première analyse mémorise dans les faits du point la région et le site alors observés. Une modification NetBox sans nouvelle version Git ne crée pas de point artificiel. Un recalcul préserve les instantanés existants. Pour les versions sans instantané antérieur, aucune géographie historique exacte ne peut être garantie.

Pour chaque borne, sélectionner la dernière observation par clé avant filtrage. Les entrées et sorties de périmètre sont valorisées au débit précédant la traversée. Le changement de débit simultané est compté dans le périmètre d’arrivée. L’écart restant après mouvements, transitions géographiques, suspensions, corrections, états initiaux et pertes de référence reste visible. Le filtre d’intervenant limite le journal, la réconciliation conserve le périmètre complet des deux stocks.

La capacité incertaine additionne uniquement les observations techniques non affectées présentant une seule direction chiffrée ou deux directions égales, hors membres et interfaces éteintes. Elle peut contenir plusieurs points d’un même service. Les exclusions comptent les identifiants distincts sans référence confirmée et les observations sans identifiant. Un secours d’un service déjà confirmé ne constitue pas un second service exclu. La couverture des observations reste distincte de la part des équipements actifs dont la dernière version accessible à la borne finale a été interprétée. La liste du parc et les habilitations restent celles du référentiel actuel. Le dénominateur du parc ne dépend pas des filtres commerciaux. Les configurations non interprétées comptent les versions hors format, binaires ou disparues sur la période.
