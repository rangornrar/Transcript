# Transcript V13 — 13.1.0

Application de bureau Windows, 100 % locale, pour transcrire des fichiers audio/vidéo
en français ou en anglais, séparer les intervenants et relire le résultat en écoutant
l'audio. Conçue pour une RTX 3080 (10 Go) et 32 Go de RAM.

V13 repart de l'architecture V12.3 (PySide6, worker séparé, file séquentielle) et
remplace le moteur de transcription et de diarisation après l'analyse des
transcriptions réelles de la V11.

## Ce qui change par rapport à la V11

| Problème constaté (V11, novembre 2026) | Correction V13 |
|---|---|
| Boucles Whisper : jusqu'à 33 min sur 59 remplacées par « Passage à retranscrire » | Détection de la parole (Silero VAD), fenêtres ≤ 28 s décodées indépendamment, aucun conditionnement sur le texte précédent |
| Une boucle supprimait tout le passage | Relance à température plus haute ; si la boucle persiste, seules les répétitions en trop sont retirées, le passage reste signalé |
| Hallucinations « Sous-titrage ST' 501 », « Merci d'avoir regardé » | Filtrées explicitement |
| Diarisation Resemblyzer qui fusionne tout le monde en une voix | pyannote `community-1` sur GPU (meilleur modèle libre actuel), repli sur la méthode V9.5 |
| 10 à 30 % des segments sans intervenant, mots coupés (« C » / « 'est ») | Fragments recollés, aucun mot sans voix, découpage aux frontières de mots |
| Changements de voix parasites au milieu des phrases | Lissage qui conserve les vraies réponses courtes (« Oui. ») |
| Correction du texte seulement, en bloc | Éditeur de relecture : lecture audio par passage, changement de voix, renommage, fusion, voix mémorisées |

## Installation

Prérequis : Windows 10/11, Python 3.11 (`py -3.11`), FFmpeg dans le `PATH`, pilote NVIDIA récent.

```powershell
cd versions\13.0.0
Set-ExecutionPolicy -Scope Process Bypass
.\installer_v13.ps1
```

L'installateur crée `.venv` dans ce dossier avec PyTorch 2.10 CUDA 12.8 (les versions
qui tournent déjà dans l'environnement V11), OpenAI Whisper, Faster-Whisper,
pyannote.audio 4 et, si possible, Resemblyzer pour la méthode V9.5. Il termine par
un diagnostic (`scripts\diagnostic_v13.py`).

### Premier lancement : modèle de séparation des voix

pyannote `community-1` est libre mais son téléchargement demande d'accepter ses
conditions une fois :

1. Se connecter sur huggingface.co et accepter les conditions de
   `pyannote/speaker-diarization-community-1`.
2. Créer un jeton en lecture (Settings → Access Tokens).
3. Dans l'application : **Réglages → Intervenants**, coller le jeton, **Télécharger le modèle**.

Le modèle est copié dans `%LOCALAPPDATA%\TranscriptPro\models\pyannote\` puis utilisé
hors ligne. Le jeton n'est pas conservé. La télémétrie de pyannote est désactivée.

## Utilisation

1. **Réglages** : profil **Prudent**, moteur, vocabulaire (sigles, noms de projets),
   participants, nombre de voix si vous le connaissez (c'est le réglage qui améliore le
   plus la diarisation).
2. **Transcrire** : ajouter les fichiers, démarrer. Chaque fichier passe par : décodage
   → repérage de la parole → transcription fenêtre par fenêtre → seconde passe sur les
   passages les moins sûrs → séparation des voix → exports.
3. **Relecture** (guide complet : [docs/GUIDE_UTILISATEUR_V13.md](docs/GUIDE_UTILISATEUR_V13.md)).
   - Ctrl+Entrée : écouter le passage · Ctrl+Espace : lecture/pause · Ctrl+←/→ : ±5 s
   - F3 : passage « à vérifier » suivant (boucle corrigée, audio difficile, mots peu sûrs, voix incertaine)
   - Double-clic ou F2 : corriger le texte · clic sur l'intervenant : changer la voix
   - Clic droit : attribuer à une voix, fusionner, couper un passage
   - Ctrl+Z / Ctrl+Y : annuler / rétablir
   - Panneau de droite : renommer, fusionner deux voix, **Mémoriser cette voix** (reconnaissance automatique ensuite),
     **Relancer la séparation des voix** (sans retranscrire, nombre de voix au choix)
   - **Enregistrer et exporter** crée des fichiers `__corrige` sans toucher aux originaux,
     et un `__reference.json` utilisable par le banc d'essai.

Fichiers produits à côté du média : `nom__brut.txt` (transcription sans intervenants,
écrit dès la fin de la transcription), `nom.txt` (+ DOCX/PDF/CSV si cochés), `nom__voix.*`
après une relance de la séparation des voix, puis `nom__corrige.*` après relecture.

Si la séparation des voix échoue, la transcription n'est pas perdue : elle s'ouvre sans
intervenants et la relecture propose de relancer la séparation. Les erreurs s'affichent
en français avec l'action à faire ; « Copier le rapport » donne les détails techniques.

### Le profil Prudent

| | Prudent | Équilibré | Rapide |
|---|---|---|---|
| Faisceau (beam) / candidats | 5 / 5 | 5 / 3 | 1 / 1 |
| Relances si boucle | 2 | 1 | 1 |
| Seconde passe (faisceau 8) | 25 % des fenêtres les moins sûres | 10 % | non |
| Texte précédent comme contexte | jamais | jamais | jamais |

L'amélioration audio « Prudent » applique un nivellement doux du volume (utile pour les
voix lointaines d'un dictaphone) **uniquement** au signal transcrit ; la séparation des
voix utilise toujours le son d'origine.

## OpenAI Whisper ou Faster-Whisper ?

OpenAI Whisper reste le moteur par défaut, parce que vous trouvez ses transcriptions
meilleures. Les deux utilisent désormais les mêmes fenêtres, les mêmes paramètres et
le même prompt : la comparaison est équitable. Faster-Whisper est généralement 2 à 4 fois
plus rapide et consomme moins de mémoire vidéo ; la qualité devrait être très proche.
Pour trancher sur vos propres enregistrements :

```powershell
# 1. Créer un extrait représentatif de 10 minutes
.\.venv\Scripts\python.exe scripts\compare_engines.py "D:\audio\R20261103-141358.WAV" --extrait 10:00-20:00 --seulement-extrait
# 2. Transcrire l'extrait dans l'application, le corriger parfaitement, enregistrer
# 3. Comparer moteurs et méthodes de diarisation
.\.venv\Scripts\python.exe scripts\compare_engines.py "D:\audio\R20261103-141358__extrait_1000-2000.wav" `
    --reference "D:\audio\R20261103-141358__extrait_1000-2000__reference.json"
```

Le rapport `…__comparaison\rapport.html` donne pour chaque combinaison le WER (mots
erronés), le DER (temps de parole mal attribué), la durée et le nombre de boucles.

## Données et migration

- Base : `%LOCALAPPDATA%\TranscriptPro\data\v13\projects-v13.db`
- Réglages : `%APPDATA%\TranscriptPro\settings-v13.json` · voix mémorisées : `speaker_profiles.json`
- Modèles Whisper : caches existants (`%USERPROFILE%\.cache\whisper`, Hugging Face) découverts en lecture seule

Importer l'historique V11 (lecture seule, idempotent) :

```powershell
.\.venv\Scripts\python.exe scripts\migrate_legacy.py --source ..\..\.transcript
.\.venv\Scripts\python.exe scripts\migrate_legacy.py --source ..\..\.transcript --execute
```

La V11 (`lancer_v10.bat`) et les V12 restent intactes et utilisables. Les documents de
conception V10–V12 sont rangés dans `docs/archives/` à la racine du dépôt ; une proposition
de rangement des anciennes versions est dans [docs/projet/PROPOSITION_ARCHIVAGE.md](docs/projet/PROPOSITION_ARCHIVAGE.md).

## Écrans

La fenêtre s'utilise dès 1000 × 640. Sous 1280 px de large, la barre latérale ne garde que
les icônes (survol = nom de la page) et les réglages du lot s'ouvrent par un bouton ; sous
1180 px, le panneau des voix de la relecture se replie (bouton « Voix »).

## Vérification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\diagnostic_v13.py
.\.venv\Scripts\python.exe scripts\capture_ui.py captures --theme sombre --taille 1366x768
```

## Limites connues

- Les paroles simultanées sont attribuées à la voix dominante (diarisation exclusive).
- Le nombre de voix automatique peut se tromper sur des voix très proches : indiquez
  le nombre exact ou des bornes quand vous le connaissez.
- Une voix mémorisée n'est reconnue qu'avec la même méthode de séparation (pyannote ou V9.5).
- Corriger le texte d'un passage efface ses horodatages de mots (le passage garde son début et sa fin).
