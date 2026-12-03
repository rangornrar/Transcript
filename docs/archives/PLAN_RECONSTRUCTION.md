# Plan de reconstruction et règle de versionnement

## Convention impérative

Les prochaines livraisons applicatives utiliseront le versionnement sémantique `MAJEUR.MINEUR.CORRECTIF` :

- **MAJEUR** : rupture de compatibilité, architecture ou expérience principale;
- **MINEUR** : fonctionnalité rétrocompatible;
- **CORRECTIF** : correction rétrocompatible.

Chaque version livrée sera créée dans un nouveau répertoire immuable :

```text
versions/
  X.Y.Z/
  X.Y+1.0/
shared/
  models/
user-data/                 # exemple de développement seulement
```

Une version précédente ne sera jamais remplacée. Le numéro exact de la première reconstruction sera choisi après clarification de l'identité actuelle V10/V11; aucun répertoire de nouvelle version n'est créé pendant la phase d'audit.

## Séparation obligatoire

- Le code d'une livraison vit exclusivement sous `versions/<semver>/`.
- Les modèles vivent hors des versions dans un emplacement commun configurable. La valeur par défaut, le format du manifeste et la stratégie de reprise des caches existants seront figés après les réponses de cadrage.
- Les données utilisateur et préférences vivent dans le répertoire de données standard de la plateforme, jamais dans le code versionné. Un chemin de développement pourra être explicitement injecté pour les tests.
- Une version doit détecter un modèle absent ou incompatible avant le traitement et proposer une action explicite; elle ne copie ni ne retélécharge silencieusement un poids déjà compatible.
- Une migration de données doit être additive, sauvegardée et réversible. Le retour à une ancienne version ne doit pas nécessiter de restaurer le code précédent puisqu'il reste intact.

## Étapes, livrables et portes de validation

### Étape 1 — Audit de l'existant — terminée

Livrables :

- `AUDIT_RECONSTRUCTION_PHASE1.md`;
- `SPECIFICATION_APPLICATION_ACTUELLE.md`;
- présent plan.

Critère : constats sourcés, distinction code/exécution/hypothèse, modèles et données identifiés sans mutation.

### Étape 2 — Cadrage utilisateur — en attente

Livrable : décisions consignées et questions fermées.

Critère : utilisateurs, plateformes, confidentialité, précision, diarisation, entrées/sorties, matériel, distribution et périmètre commercial arbitrés par le propriétaire.

### Étape 3 — Conception cible

Livrables : spécification fonctionnelle cible, parcours UX, proposition d'interface vérifiable, architecture, structure de stockage, migration, stratégie de tests/distribution et matrice de licences.

Critère : critères d'acceptation testables, aucun choix métier inventé, architecture compatible avec les décisions de l'étape 2.

### Étape 4 — Réalisation dans `versions/<semver>/`

Livrables : application complète, dépendances déclarées, migration, tests et documentation.

Critère : aucune modification destructive d'une version antérieure; modèles partagés; données externes au code; UI réactive; erreurs, annulation et fichiers longs testés.

### Étape 5 — Vérification et livraison

Livrables : résultats de tests, contrôle visuel, guide installation/mise à jour/retour arrière, limites et risques.

Critère : seuls les tests réellement exécutés sont déclarés réussis; aucune promesse GPU, plateforme ou packaging sans preuve.

## Stratégie de passage et retour arrière — principe initial

1. Installer la nouvelle version à côté des anciennes.
2. Inventorier et sauvegarder les données avant migration.
3. Pointer la version vers le répertoire commun de modèles sans déplacer les caches historiques au premier lancement.
4. Migrer les données vers un schéma versionné en conservant une sauvegarde lisible.
5. Pour revenir en arrière, relancer le répertoire de version précédent et son lanceur; ne jamais rétrograder silencieusement une base ayant subi une migration incompatible.

La procédure exacte dépendra des plateformes et du mode de distribution retenus.
