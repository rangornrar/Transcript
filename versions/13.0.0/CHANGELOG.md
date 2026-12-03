# Changelog

## 13.1.0 — 2026-12-03

Sprints 2 (« ne plus perdre de travail ») et 5 (« confort ») de l'audit (`docs/AUDIT_V13.md`).

**Ne plus perdre de travail**

- Point de reprise : la transcription brute est enregistrée dans l'historique (et dans `__brut.txt`) dès la fin de la transcription, avant la séparation des voix.
- Si la séparation des voix échoue (CUDA, mémoire, modèle), la transcription est conservée sans intervenants, avec un avertissement, au lieu de tout perdre.
- Relecture › « Relancer la séparation des voix… » : refait uniquement la séparation (nombre de voix au choix ou automatique) à partir de la transcription enregistrée, sans retranscrire. Exports en `__voix.*`. En cas d'échec, le résultat précédent reste intact ; les anciennes corrections sont gardées dans `previous_corrected_segments`.
- Messages d'erreur en français courant avec l'action à faire (bibliothèques NVIDIA, mémoire de la carte graphique, pilote, FFmpeg, fichier illisible ou introuvable, modèle manquant, disque plein, accès refusé) ; « Détails techniques » et « Copier le rapport » (message + trace complète).
- Annuler / rétablir dans la relecture (Ctrl+Z, Ctrl+Y ou Ctrl+Maj+Z, boutons dans l'en-tête), 200 étapes : texte, changement de voix, renommage, fusion de voix, fusion et coupe de passages.

**Confort**

- Relecture : seules les lignes modifiées sont redessinées. Changement de voix sur 1 100 passages : 7 ms au lieu de 320 ms ; les couleurs des voix sont calculées une fois par rendu.
- Petits écrans : fenêtre utilisable dès 1000 × 640. Sous 1280 px, barre latérale en icônes et « Réglages du lot » derrière un bouton ; sous 1180 px, le panneau des voix de la relecture se replie (bouton « Voix »).
- `scripts/capture_ui.py --taille 1024x768` ; captures 1024 × 768, 1366 × 768 et 1440 × 900 en CI.
- `docs/GUIDE_UTILISATEUR_V13.md` ; README à jour ; documents V10–V12 rangés dans `docs/archives/` à la racine du dépôt ; proposition d'archivage des versions V8–V12 (`docs/projet/PROPOSITION_ARCHIVAGE.md`, à valider).

## 13.0.3 — 2026-12-03

Sprint 1 de l'audit du 2 décembre (`docs/AUDIT_V13.md`).

- Correction « Une file est déjà active » : un fichier ajouté après (ou pendant) un lot est confié au worker déjà ouvert, sans recharger le modèle. Le worker n'est remplacé que si le moteur, le modèle ou le matériel ont changé, et seulement quand la file est vide.
- Lancer de nouveaux fichiers ne fait plus disparaître de la file ceux en cours ou terminés ; « Vider la file » ne retire jamais le fichier en cours ; le bouton × sur un fichier en cours propose de l'annuler.
- Le nom du fichier n'apparaît plus en double sur la ligne sélectionnée.
- Version unique : `pyproject.toml` alimente l'interface, « À propos » et l'installateur (`/DAppVersion` passé par `build_v13.ps1`).
- Analyse ruff sans avertissement ; CI GitHub Actions `windows-latest` (ruff, tests, démarrage réel de l'interface et captures des écrans en clair et sombre).
- `scripts/capture_ui.py` : captures de tous les écrans sans moteur ni modèle.

## Préparation commerciale (incluse, installateur pas encore construit)

- Ressources livrées (`bundle.py`) : FFmpeg LGPL et modèle pyannote community-1 embarqués, sans jeton Hugging Face pour le client ; sans effet en développement.
- Réglages › À propos › « Licences et mentions » (attributions CC-BY, LGPL, MIT…).
- `scripts/generate_third_party_notices.py` : inventaire des licences depuis l'environnement installé (`THIRD_PARTY_NOTICES.md`, `licenses/`).
- Empaquetage : `packaging/transcript_v13.spec` (PyInstaller, mode dossier), `packaging/transcript_v13.iss` (Inno Setup), `scripts/build_v13.ps1` (refuse un FFmpeg GPL), modèle de CLUF. Voir `docs/EMPAQUETAGE.md`.
- `run_v13.py` : `multiprocessing.freeze_support()` pour l'exécutable figé.

## 13.0.2 — 2026-11-23

- Correction « WinError 127 … cudnn_engines_precompiled64_9.dll » avec Faster-Whisper : la détection CUDA chargeait le cuDNN d'une installation système avant celui de PyTorch. PyTorch est désormais importé en premier et seules ses DLL (torch/lib) sont utilisées quand elles sont complètes.

## 13.0.1 — 2026-11-19 · Interface

- Nouvelle interface selon les maquettes validées : navigation latérale, suivi en 6 étapes, file en tableau, récapitulatif du lot.
- Relecture : frise colorée des intervenants (cliquable), lecteur avec vitesse, cartes d'intervenants, raccourcis visibles.
- Réglages en cartes avec explications, choix du profil et de l'amélioration audio en cartes, nombre de voix exact ou par bornes.
- Historique filtrable (recherche, état) et import de l'historique V11 depuis l'interface.
- Thèmes clair et sombre au choix (Réglages › Exports et apparence).
- Correction du texte sombre sur fond sombre : style Fusion, palette complète appliquée à toute l'application (popups, menus, dialogues compris) et feuille de style couvrant chaque widget ; test de non-régression qui simule le mode sombre de Windows et exige un contraste ≥ 4,5:1.
- Correction : la vérification de pyannote ne plante plus quand le paquet est absent.

## 13.0.0 — 2026-11-19

Base : V12.3.0 (PySide6). Refonte du moteur après analyse des transcriptions V11 du 3 novembre 2026
(jusqu'à 56 % d'un fichier perdu en boucles, diarisation réduite à une voix, 10 à 30 % de segments sans intervenant).

Transcription
- Détection de la parole Silero VAD (avec repli énergétique) et fenêtres de décodage ≤ 28 s.
- Profils Prudent / Équilibré / Rapide partagés par OpenAI Whisper et Faster-Whisper ; plus jamais de conditionnement sur le texte précédent.
- Détection des boucles par fenêtre, relance à température plus haute, réduction des seules répétitions en excès si la boucle persiste.
- Filtre des hallucinations connues (« Sous-titrage ST' 501 », « Merci d'avoir regardé »…).
- Seconde passe (faisceau 8) sur les fenêtres les moins sûres, conservée seulement si elle améliore le score.
- Vocabulaire, participants et contexte injectés dans un prompt fixe.
- Amélioration audio « Prudent » appliquée au seul signal transcrit ; décodage FFmpeg unique du média.
- Détection CUDA compatible cuDNN 9 (CTranslate2 ≥ 4.5) via les DLL embarquées par PyTorch.

Intervenants
- pyannote `speaker-diarization-community-1` sur GPU, mode exclusif, nombre exact ou bornes.
- Repli automatique sur la méthode V9.5 (Resemblyzer, silhouette) si pyannote est indisponible.
- Libération de Whisper avant pyannote quand la VRAM libre passe sous 3 Go, et nouvelle tentative en cas de saturation.
- Nouvel alignement mots ↔ tours de parole : fragments recollés, aucun mot sans voix, absorption des micro-changements, conservation des réponses courtes.
- Voix mémorisées (empreintes moyennées par moteur), reconnaissance automatique avec marge anti-confusion.
- Télémétrie pyannote désactivée.

Relecture
- Nouvel éditeur : tableau des passages, lecture audio synchronisée, vitesse, F3 « à vérifier suivant ».
- Changement de voix par passage ou sélection, renommage, fusion de voix, nouvelle voix, fusion/coupe de passages.
- Exports `__corrige` avec intervenants et `__reference.json` pour le banc d'essai.

Outils
- `scripts/compare_engines.py` : extrait, puis WER/DER de chaque moteur × méthode de diarisation, rapport HTML.
- `scripts/diagnostic_v13.py` : état GPU, moteurs, modèles, FFmpeg.
- Installateur aligné sur l'environnement V11 opérationnel (torch 2.10 cu128, pyannote 4).
