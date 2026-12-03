# Catalogue commun de modèles

Ce dossier versionne uniquement des descripteurs. Les poids ne doivent jamais être ajoutés au dépôt.

Les emplacements de poids sont résolus dans cet ordre : option de lancement, variable `TRANSCRIPT_MODELS_DIR`, préférence utilisateur, répertoire géré dans `%LOCALAPPDATA%`, puis caches externes déclarés en lecture seule.

Le catalogue n'affirme pas qu'un modèle est installé. Chaque version doit vérifier le chemin, la révision et la compatibilité du backend avant de lancer un traitement.
