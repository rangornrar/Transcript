# Audit de reconstruction — phase 1

Date : 2026-09-23  
Branche de travail : `codex/audit-reconstruction`  
Périmètre : état du dépôt `H:\Dev\Transcript` avant toute nouvelle version.

## Méthode et niveau de preuve

Ce rapport emploie trois niveaux :

- **Observé dans le code** : comportement établi par lecture d'un fichier ou d'un symbole cité.
- **Vérifié à l'exécution** : commande réellement exécutée dans l'environnement courant.
- **Hypothèse / non vérifié** : déduction plausible qui nécessite encore une exécution représentative.

Aucune dépendance n'a été installée, aucun média n'a été transcrit, et aucun modèle, réglage ou projet existant n'a été déplacé ou supprimé.

## 1. État du dépôt et des versions

### Observé dans le code et le dépôt

- Le dépôt mélange plusieurs scripts historiques autonomes (`transcript_pro_v8.py`, `transcript_pro_v9.py` à `transcript_pro_v9_5.py`) et une application modulaire sous `src/transcription_app/`.
- La version affichée n'est pas cohérente : `pyproject.toml` et le titre de `TranscriptApp.__init__` annoncent `11.0.0`, tandis que `src/transcription_app/__init__.py`, certains lanceurs, textes UI et documents annoncent `10.2.4` ou « V10 ».
- Le point d'entrée moderne est `run_v10.py`; `pyproject.toml` expose aussi `transcription_app.ui.app:main`.
- L'application moderne n'est pas isolée dans `versions/<version>/`. Les scripts historiques restent à la racine. Cela ne satisfait pas encore la règle de livraison demandée, mais aucune nouvelle version applicative n'est créée pendant cette phase d'audit.
- Avant l'audit, Git suivait essentiellement la V8; la V9/V11, les tests, la documentation et `.gitignore` apparaissaient non suivis. Ils ont été laissés en place. Une branche dédiée `codex/audit-reconstruction` a été créée dans le checkout courant, car un nouveau worktree n'aurait pas inclus cet état non suivi.
- `.gitignore` protège `.transcript/`, les environnements et caches Python, mais pas les fichiers audio ni les transcriptions texte; une inclusion accidentelle de données sensibles reste possible.

### Vérifié à l'exécution

- Branche initiale : `v8`, commit `e76eade`; branche de travail créée avec succès.
- Le répertoire `.transcript/` existant contient notamment `settings.json`, `projects.db`, une sauvegarde de base et des captures d'interface.
- La base `projects.db` fait environ 40 Mo, contient 25 tâches et son contrôle SQLite d'intégrité renvoie `ok`.

## 2. Architecture et maintenabilité

### Observé dans le code

- La structure moderne sépare correctement plusieurs responsabilités :
  - domaine : `src/transcription_app/domain/`;
  - orchestration : `application/queue.py`, classe `JobQueue`;
  - infrastructure : transcription, audio, diarisation, export, persistence;
  - interface : `ui/app.py`, classe `TranscriptApp`.
- `JobQueue` utilise un `ThreadPoolExecutor(max_workers=1)` et exécute les traitements hors du thread Tkinter (`application/queue.py:25-50`).
- Les tâches, checkpoints et corrections sont persistés dans SQLite par `ProjectStore` (`infrastructure/persistence.py:27`). Les préférences et exports utilisent une écriture temporaire puis un remplacement atomique (`config/settings.py:90`, `infrastructure/export.py:30`).
- L'interface reste volumineuse (environ 1 600 lignes) et concentre navigation, validation, édition, historique, export et une partie de la coordination. La séparation est donc réelle mais incomplète.
- `AudioPreprocessor.prepare` importe encore le monolithe `transcript_pro_v9_5.TranscriptionEngine` (`infrastructure/audio.py:31-48`). Cette dépendance transversale fragilise l'isolation et le packaging.
- Plusieurs réglages existent mais ne pilotent pas l'exécution : `max_parallel_jobs`, `chunk_seconds`, `overlap_seconds`, `theme`, `ui_language`, `advanced_mode` et `export_format` (`config/settings.py:27-50`).

## 3. Fonctionnalités réellement implémentées

### Import et traitement par lots

**Observé dans le code**

- Sélection multiple de fichiers par `TranscriptApp._add_files` (`ui/app.py:1154`). Le filtre propose WAV, MP3, M4A, MP4, FLAC, WEBM et MKV, plus « Tous les fichiers ».
- Un `TranscriptionJob` est créé par fichier. Le traitement est strictement séquentiel malgré le champ de configuration `max_parallel_jobs` (`JobQueue.__init__`, `application/queue.py:37`).
- Pas d'import de dossier, glisser-déposer, URL, cloud ou presse-papiers observé.
- Le décodage, le découpage et plusieurs analyses reposent sur FFmpeg/FFprobe.

### Moteurs, modèles, langues et matériel

**Observé dans le code**

- `WhisperEngine` gère `auto`, `faster-whisper` et `openai-whisper` localement (`infrastructure/transcription.py:40`). « OpenAI Whisper » désigne ici le paquet local, pas l'API OpenAI.
- Modèles Whisper exposés : tiny, base, small, medium, turbo, large-v3 et distil-large-v3.
- Modèles alternatifs : Parakeet TDT, Canary et Voxtral, chargés via Transformers ou NeMo par `TransformersEngine` (`transcription.py:484`). Leur résultat actuel est un segment unique, sans horodatage mot à mot; l'UI interdit leur diarisation.
- Langues UI : auto, français, anglais, allemand, espagnol. Canary force le français en mode auto; le prompt Voxtral est codé en français; Parakeet ne consomme pas explicitement le choix de langue. Le sélecteur est donc plus large que le support réellement homogène.
- CUDA est choisi automatiquement quand `torch.cuda.is_available()` est vrai. Faster-Whisper utilise FP16 sur CUDA et int8 sur CPU; OpenAI Whisper utilise FP16 sur CUDA. Il n'existe ni sélecteur de device, ni réglage du type de calcul, ni repli explicite après dépassement mémoire.
- La diarisation Resemblyzer est volontairement exécutée sur CPU.

### Qualité, fichiers longs et reprise

**Observé dans le code**

- Prétraitement prudent hérité de V9.5, avec conservation de la chronologie, analyse audio et filtres FFmpeg (`infrastructure/audio.py:28`, `transcript_pro_v9_5.py`, `prepare_audio`).
- Détection de canaux stéréo distincts et transcription séparée, puis fusion anti-repisse (`AudioPreprocessor._prepare_distinct_channels`, `domain/segments.py:43`).
- Découpage des longs fichiers pour Faster-Whisper, chevauchement et déduplication de frontière (`WhisperEngine._transcribe_chunked`, `transcription.py:157`). OpenAI Whisper n'est volontairement pas redécoupé extérieurement.
- Score heuristique de confiance, détection de répétitions anormales, conservation du brut et seconde passe ciblée sur au plus 12 passages (`transcription.py:_quality_score`, `domain/segments.py`, `refinement.py:TranscriptRefiner`). Ce score n'est pas une probabilité calibrée.
- Checkpoint immédiatement après l'inférence et reprise sans retranscription quand les données nécessaires existent (`JobQueue._run`, `application/queue.py:75-207`).
- Annulation coopérative entre étapes/blocs. Elle ne peut pas interrompre immédiatement un appel natif bloquant à Whisper, Transformers, NeMo ou certains appels FFmpeg.

### Diarisation et intervenants

**Observé dans le code**

- Diarisation locale par Resemblyzer/scikit-learn, VAD optionnel, empreintes par fenêtres, regroupement automatique jusqu'à dix voix et alignement sur les mots (`LocalSpeakerDiarizer`, `infrastructure/diarization.py:29`).
- Correction de texte, attribution manuelle, renommage et fusion de voix dans l'UI (`TranscriptApp._edit_selected_segment`, `_assign_selected_speaker`, `_rename_speaker`).
- Profils vocaux persistants dans `.transcript/speaker_profiles.json`; l'enrôlement n'existe qu'en ligne de commande (`scripts/enroll_speaker.py`).
- Le rapprochement de profils ne présente pas de seuil minimal clairement appliqué; une attribution faible peut donc être proposée comme nom.

### Mode micro

**Observé dans le code**

- `LiveTranscriber` capture un WAV mono 16 kHz, produit un aperçu par fenêtres de huit secondes, puis retranscrit le fichier complet à l'arrêt (`infrastructure/live.py:15`).
- Deux files internes ne sont pas bornées; si l'inférence est plus lente que la capture, la mémoire peut croître.
- Les exports du mode micro sont imposés à TXT/JSON/SRT, indépendamment des choix de la page principale (`TranscriptApp._live_finished`, `ui/app.py:789`).

### Exports

**Observé dans le code**

- `export_segments` gère TXT, Markdown, compte-rendu Markdown, JSON, CSV, SRT et VTT en UTF-8 (`infrastructure/export.py:30`).
- Les exports évitent l'écrasement par suffixes et utilisent une écriture atomique.
- La file produit toujours un TXT brut suffixé `__brut`, puis les formats cochés (`JobQueue._run`, `application/queue.py:232-240`). Ce comportement n'est pas clairement annoncé dans l'UI.
- Par défaut, une sortie vide revient à côté du fichier source; un dossier global peut être choisi.

## 4. Configuration, données, secrets et confidentialité

### Observé dans le code

- Préférences : `.transcript/settings.json`; projets : `.transcript/projects.db`; profils : `.transcript/speaker_profiles.json` (`TranscriptApp.__init__`, `JobQueue.__init__`).
- Ces chemins sont relatifs au répertoire courant. Lancer le script console depuis un autre dossier peut donc créer un autre espace de données, ce qui contredit la séparation fiable entre code et données utilisateur.
- La base SQLite conserve en clair chemins absolus, transcriptions, participants, contexte, erreurs et résultats. Aucun chiffrement ni politique de rétention n'est implémenté.
- Aucun appel explicite à une API distante, télémétrie ou client HTTP n'a été trouvé dans `src/`. Les bibliothèques de modèles peuvent toutefois contacter leurs dépôts lors d'un premier chargement si les poids manquent.
- Aucun secret actif n'a été trouvé dans la configuration moderne. Le très ancien `transcript_pro_diarization.py` sait cependant écrire un jeton Hugging Face en clair dans un JSON; aucun jeton réel n'a été observé.
- Les journaux modernes vivent surtout dans un widget Tkinter et le dernier état SQLite : pas de journal structuré persistant, rotation, niveaux, timestamps complets ni rapport de crash.

## 5. Modèles présents et réutilisabilité

### Vérifié à l'exécution, sans déplacement

Les variables `HF_HOME`, `HUGGINGFACE_HUB_CACHE`, `TRANSFORMERS_CACHE`, `TORCH_HOME` et `XDG_CACHE_HOME` ne sont pas définies. Les caches implicites suivants existent :

- `C:\Users\user\.cache\whisper` : `base.pt`, `small.pt`, `medium.pt`, `large-v3.pt`, `large-v3-turbo.pt` (environ 6,5 Go au total);
- `C:\Users\user\.cache\huggingface\hub` : notamment `Systran/faster-whisper-large-v3`, `Systran/faster-distil-whisper-large-v3` et `mobiuslabsgmbh/faster-whisper-large-v3-turbo`; le cache entier contient aussi de nombreux modèles sans rapport avec cette application;
- `C:\Users\user\.cache\torch\hub\checkpoints` existe, sans modèle de transcription pertinent identifié.

### Conclusion et hypothèse

- **Observé** : le code ne passe aucun `download_root`, `cache_dir` ni chemin de modèles aux chargeurs. Il dépend donc des caches par défaut de chaque bibliothèque.
- **Hypothèse à valider pendant la conception** : les poids Whisper et Hugging Face identifiés sont réutilisables sans téléchargement si la future version pointe explicitement vers ces caches ou vers un répertoire commun compatible. La compatibilité exacte doit être testée par backend, modèle et version de bibliothèque avant toute migration.
- Aucun modèle existant n'a été supprimé, déplacé ou copié.

## 6. Parcours UX observés

### Parcours principal

1. Ajouter un ou plusieurs médias et choisir profil, moteur, modèle, langue, voix, traitement, reprise et exports (`_build_new_page`, `_add_files`).
2. Lancer et suivre chaque tâche dans la file (`_build_queue_page`, `_drain_events`).
3. Consulter les segments, filtrer ceux à vérifier, corriger le texte ou la voix (`_build_results_page`).
4. Renommer/fusionner les intervenants (`_build_speakers_page`).
5. Réexporter ou ouvrir le dossier de sortie.
6. Retrouver une tâche dans l'historique (`_build_history_page`).

### Points positifs observés

- Séparation conceptuelle claire entre préparation, file, résultats, intervenants et historique.
- États textuels en plus des couleurs; progression par étape et heartbeat toutes les dix secondes.
- Erreurs de disponibilité contrôlées avant soumission; corrections persistées.
- Conservation explicite du brut et prudence sur l'identité des voix.

### Problèmes vérifiés dans le code

- Les réglages sont copiés dans les tâches au moment de l'ajout, mais le moteur validé au lancement vient des contrôles courants. Modifier les réglages entre ajout et lancement peut donc exécuter une combinaison différente de celle attendue (`_add_files`, `ui/app.py:1162-1185`; `_start`, `1217-1248`).
- Le bandeau initial affirme que le moteur local est prêt avant vérification réelle.
- Plusieurs boutons restent actifs sans sélection et échouent silencieusement.
- L'historique ouvre aussi erreurs et tâches incomplètes comme s'il s'agissait de résultats.
- La progression dite globale reflète le dernier événement, pas le lot complet.
- Aucune notification claire de fin ni appel à relire le résultat; les erreurs longues sont comprimées dans un libellé.
- Aucun ascenseur explicite n'est câblé aux principaux tableaux; les aides sont uniquement au survol souris.
- La correction utilise un petit dialogue mono-ligne, peu adapté aux longs segments.
- La fermeture ne prévient pas clairement qu'un traitement est actif; `shutdown(wait=False)` peut laisser le worker terminer son appel courant.
- Les captures dans `site/assets/screenshots` représentent une ancienne UI et non le shell actuel à barre latérale.

### Non vérifié visuellement

Le rendu natif actuel, le contraste, le redimensionnement, l'ordre de tabulation, le lecteur d'écran et le comportement avec mise à l'échelle Windows/macOS restent à tester. Le smoke test Tkinter a échoué avant création de la fenêtre faute de `init.tcl` utilisable dans l'installation Miniconda courante.

## 7. Installation, dépendances et portabilité

### Observé

- `pyproject.toml` exige Python >= 3.10, ne fixe pas précisément les versions et ne déclare pas d'extra Faster-Whisper/diarisation malgré leur utilisation. L'extra Transformers ne couvre pas Canary/NeMo.
- `lancer_v10.bat` privilégie le dossier `venv` présent; ce dernier référence un Python supprimé. Le lancement Windows par ce fichier échoue donc dans l'état courant.
- Le prétraitement dépend d'un module V9.5 situé hors du paquet moderne.
- `scripts/check_environment.py` ne vérifie pas tous les composants réellement utilisés, les permissions d'écriture, l'espace disque ni les caches de modèles.
- `os.startfile` rend l'ouverture du dossier de sortie spécifique à Windows.

### Vérifié à l'exécution

- `venv\Scripts\python.exe` ne démarre pas : son interpréteur cible n'existe plus.
- Le Python global Miniconda est 3.11.5; `py -3` pointe vers Python 3.9, incompatible avec l'exigence du paquet.
- Tkinter est importable et FFmpeg est détecté.
- Modules trouvés dans le Python global : `torch`, `transformers`, `sklearn`, `numpy`.
- Modules absents : `whisper`, `faster_whisper`, `sounddevice`, `resemblyzer`, `webrtcvad`, `pytest`. CUDA n'est pas disponible dans ce runtime.
- Analyse syntaxique AST réussie pour les 21 fichiers Python de `src` et `run_v10.py`.
- Le démarrage complet échoue avec `TclError: Can't find a usable init.tcl`; aucune fenêtre n'a été rendue.

## 8. Tests

### Observé

- 43 tests couvrent logique de segments, qualité, exports, migration partielle de réglages, persistence, reprise, erreurs de file et alignement de diarisation (`tests_v10/`).
- Ils utilisent des moteurs factices et des répertoires temporaires; ils ne valident pas de vrai modèle.
- `docs/archives/TESTS_V10.md` mentionne un smoke test Tkinter séparé, mais aucun fichier de test correspondant n'a été trouvé.

### Vérifié à l'exécution

- `python -m pytest -q` et `py -3.9 -m pytest -q` échouent tous deux avec `No module named pytest`.
- Aucun test unitaire n'a donc été déclaré réussi.
- Aucun test de transcription, GPU, diarisation réelle, micro, distribution ou installation propre n'a été exécuté.

## 9. Synthèse des risques

### À conserver comme comportements utiles

- Traitement local par défaut, brut conservé, exports non destructifs.
- File en arrière-plan, progression, checkpoints, reprise et annulation coopérative.
- Traitement des fichiers longs, canaux stéréo, seconde passe ciblée et correction manuelle.
- Séparation conceptuelle domaine/application/infrastructure/UI et persistence SQLite.

### À corriger avant une commercialisation

- Versionnement et arborescence non conformes; stockage utilisateur dépendant du répertoire courant.
- Installation non reproductible, lanceur cassé, dépendances incomplètes et tests non exécutables dans l'environnement courant.
- Gestion implicite et non configurable des caches de modèles.
- Incohérence réglages/tâches au lancement, progression de lot trompeuse et états/action UX insuffisants.
- Annulation limitée dans les appels bloquants, mémoire potentiellement non bornée en mode micro, modèles jamais évincés.
- Absence de politique de confidentialité/rétention, de logs structurés et de protection contre l'ajout Git de médias.
- Licences et droits de redistribution des bibliothèques, FFmpeg et poids de modèles non vérifiés dans cette phase.

### Intentions ambiguës à faire trancher

- Version fonctionnelle de référence : scripts V9.5, code modulaire affiché V11, ou sous-ensemble précis.
- Niveau de support des modèles alternatifs et du direct micro.
- Sortie systématique du brut, emplacement par défaut des exports et conservation de l'historique.
- Priorité entre simplicité locale, diarisation avancée, portabilité macOS/Linux et distribution commerciale.

