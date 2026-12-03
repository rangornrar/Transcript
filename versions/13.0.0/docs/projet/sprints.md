# Suivi des sprints — Transcript V13

Issu de l'audit du 2 décembre 2026 (`docs/AUDIT_V13.md`). Statuts : à faire · en cours · fait.
« Qui » : **Claude** (code, tests, docs) ou **Patrick** (ce qui demande le PC, un compte ou une décision).

## Sprint 1 — Sécuriser (1 jour)

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Créer la branche `v13`, compléter `.gitignore` (venv, vendor, modèles, builds), commit initial de `versions/13.0.0` | Claude | 1 | `git log` contient la V13, aucun binaire ni modèle versionné | fait (03/12) |
| Pousser la branche sur GitHub | Patrick (identifiants) | 1 | Branche visible sur `rangornrar/Transcript` | fait (03/12) |
| Appliquer le correctif 13.0.3 « file déjà active » | Claude | 2 | 2 tests de non-régression verts ; nouveau fichier lancé après un lot sans redémarrer | fait (03/12) |
| Version unique lue depuis `pyproject.toml` (UI, À propos, installateur) | Claude | 6 | Test : version affichée = version du paquet | fait (03/12) |
| CI GitHub Actions `windows-latest` : ruff + pytest + démarrage UI avec capture | Claude | 5, 17 | Workflow vert, capture relue | fait (03/12) |
| Recette : ajouter un fichier après un lot terminé | Patrick | 2 | Le second fichier se lance | à faire |

## Sprint 2 — Ne plus perdre de travail (2 jours)

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Enregistrer le brut ASR avant la diarisation ; en cas d'échec, résultat brut conservé | Claude | 3 | Test : diariseur en erreur → brut présent dans l'historique | fait (03/12) |
| Action « Relancer la séparation des voix » depuis l'historique et la relecture | Claude | 3 | Test du contrôleur + capture | fait (03/12) — depuis la relecture (ouverte depuis l'historique) |
| Messages d'erreur traduits avec action proposée, détails techniques copiables | Claude | 8 | Tests sur CUDA/VRAM/FFmpeg/modèle/fichier ; capture relue | fait (03/12) |
| Annuler / rétablir dans la relecture (Ctrl+Z / Ctrl+Y) | Claude | 9 | Test : chaque action annulée rend l'état initial | fait (03/12) |
| Recette sur un vrai fichier long | Patrick | 3, 8, 9 | Pas de perte ; erreurs compréhensibles | à faire |

## Sprint 3 — Prouver la qualité (1 jour)

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Choisir un extrait représentatif de 10 min, le transcrire et le corriger parfaitement | Patrick (≈ 20 min) | 4 | `…__reference.json` créé | à faire |
| Lancer `compare_engines.py` (OpenAI Whisper / Faster-Whisper × pyannote / V9.5) | Patrick ou Claude via le PC | 4 | `rapport.html` produit | à faire |
| Consigner les résultats et fixer le moteur par défaut | Claude | 4 | `docs/VALIDATION.md` daté | à faire |

## Sprint 4 — Livrer (2 à 3 jours)

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Installer PyInstaller et Inno Setup, premier `build_v13.ps1 -Installateur` | Patrick (PC) + Claude (corrections) | 7 | `Transcript-<version>-setup.exe` produit | à faire |
| Test d'acceptation sur un compte Windows neuf, sans Python ni FFmpeg, réseau coupé | Patrick | 7 | Transcription diarisée réussie | à faire |
| Textes de licence manquants ; décision sur la méthode V9.5 (Resemblyzer) | Claude + décision Patrick | 11 | Inventaire sans manque | à faire |
| Consentement et gestion des voix mémorisées (RGPD) | Claude | 10 | Parcours testé, mention CLUF | à faire |
| Certificat de signature de code | Patrick (achat) | 7 | Setup signé | à faire |

## Sprint 5 — Confort (2 jours)

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Guide utilisateur V13, README à jour, archivage des docs V10–V12 | Claude | 12 | Liens valides depuis le paquet | fait (03/12) |
| Mise en page sous 1280 px (panneaux escamotables) | Claude | 13 | Captures 1024 × 768 et 1366 × 768 relues | fait (03/12) |
| Mise à jour ligne par ligne dans la relecture | Claude | 15 | Changement de voix < 50 ms sur 1 100 passages | fait (03/12) — 7 ms mesurées |
| Archiver V8–V12 et unifier les lanceurs | Claude (proposition) + Patrick (validation) | 16 | Arborescence décrite dans le README | proposition faite (03/12), attend la validation de Patrick |

## Option

| Tâche | Qui | Constat | Critère de fin | Statut |
|---|---|---|---|---|
| Interface anglaise (catalogues Qt, test de parité) | Claude | 14 | Décision de vendre hors France prise | à décider |
