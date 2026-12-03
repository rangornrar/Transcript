# Architecture cible — Transcript 12.0.0

## Vue générale

```text
PySide6 presentation
        |
application services / immutable JobSpec
        |
worker supervisor <-> separate inference process
        |
ASR | audio/FFmpeg | diarization | exports | SQLite | models
```

Le processus UI ne charge ni Torch ni CUDA. Un worker séquentiel exécute le pipeline et publie des événements versionnés. Cette frontière permet de remplacer un worker bloqué sans geler l'interface.

## Pipeline

```text
Probe -> Preflight -> Prepare -> Chunk/ASR -> Quality -> Diarize -> Persist -> Export
```

- Checkpoint atomique après chaque bloc et grande étape.
- Manifeste de checkpoint avec version, backend, modèle, langue et options.
- Temporaires par tâche et nettoyage contrôlé.
- Annulation coopérative, puis terminaison du worker si nécessaire.

## Répertoires

```text
versions/12.0.0/                     code immuable de cette livraison
shared/model-manifests/              catalogue versionné, sans poids
%LOCALAPPDATA%/Transcript/data/      projets et sauvegardes
%LOCALAPPDATA%/Transcript/models/    poids gérés par défaut
%LOCALAPPDATA%/Transcript/logs/      journaux structurés
%LOCALAPPDATA%/Transcript/temp/      temporaires
```

Ordre de résolution du répertoire de modèles : option CLI, variable `TRANSCRIPT_MODELS_DIR`, préférence enregistrée, valeur par défaut, puis caches externes déclarés en lecture seule.

## Modèles

Chaque modèle possède un descripteur : backend, identifiant, révision, langues, chemin, taille, hash éventuel, appareils et types de calcul compatibles. Les poids OpenAI Whisper ne sont jamais présentés comme interchangeables avec les conversions CTranslate2.

## Persistence et migration

- Nouvelle base V12; aucune migration en place de `.transcript/projects.db`.
- Import transactionnel et idempotent, payload historique conservé.
- Paramètres inconnus conservés sous `legacy`.
- Rapport de migration avec empreintes, compteurs et avertissements.
- Retour arrière par lancement de l'ancienne version sur ses données intactes.

## Distribution

- PyInstaller `onedir` + installateur Windows après validation sur machine propre.
- Build CPU de base; accélération NVIDIA qualifiée séparément.
- FFmpeg détecté ou build LGPL maîtrisé; aucun build `nonfree` redistribué.
- SBOM et notices générés depuis les artefacts réellement inclus.

