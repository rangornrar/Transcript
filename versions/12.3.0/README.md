# Transcript V12 — 12.3.0

Application de bureau Windows locale pour transcrire des fichiers audio/vidéo et le microphone, en français ou en anglais explicitement choisis. Le microphone enregistre un WAV complet tout en affichant une transcription progressive. Faster-Whisper est le moteur principal. L’application traite une file séquentielle dans un processus séparé, peut distinguer les intervenants, conserve un historique local et exporte en TXT, DOCX, PDF et CSV.

La V12.3.0 est entièrement isolée sous `versions/12.3.0`. Sa diarisation analyse la parole à 4 Hz, filtre les silences sans déplacer la chronologie et découpe les segments Whisper au niveau des mots lorsqu'un changement de voix est confirmé. Les données, réglages et modèles sont stockés hors du code afin de permettre une mise à jour ou un retour arrière sans perte.

## Installation Windows

Prérequis : Windows 10/11 64 bits, Python 3.11, FFmpeg/FFprobe dans le `PATH`. Un processeur seul est supporté ; une carte NVIDIA CUDA est optionnelle.

Depuis PowerShell, dans ce dossier :

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\installer_v12.ps1
```

L’installation crée uniquement `.venv` dans le dossier V12 et installe l’interface, Faster-Whisper, la diarisation, le microphone, les exporteurs et les tests. Pour ajouter le moteur OpenAI Whisper de compatibilité :

```powershell
.\installer_v12.ps1 -IncludeOpenAI
```

## Démarrage

Double-cliquer sur `lancer_v12.bat`, ou lancer :

```powershell
.\.venv\Scripts\python.exe run_v12.py
```

Flux recommandé :

1. Ouvrir **Réglages**, choisir Français ou English, le modèle, le matériel et les exports.
2. Ajouter un ou plusieurs fichiers.
3. Cliquer sur **Démarrer la transcription**.
4. Confirmer le téléchargement si le modèle demandé n’existe pas localement. Aucun téléchargement n’est silencieux.
5. Relire/corriger le résultat. Un enregistrement corrigé produit de nouveaux fichiers suffixés `__corrige` ; les exports existants ne sont pas écrasés.

Pour le microphone, ouvrir **Microphone** puis cliquer sur **Démarrer l’enregistrement + direct**. Les phrases apparaissent par fenêtres d’environ cinq secondes. **Arrêter et finaliser** conserve le WAV original, termine les derniers blocs du direct et lance automatiquement une transcription complète, utilisée pour l’historique et les exports.

TXT reste toujours activé. DOCX, PDF et CSV sont optionnels. Le traitement est local ; aucun audio n’est envoyé vers un service en ligne.

### Tours de parole plus naturels

La diarisation lisse les changements de voix isolés avant d’aligner les mots. Une courte détection `A → B → A` dans une parole continue est rattachée à A. Un changement stable est conservé, et un silence d’au moins 0,7 seconde autorise immédiatement une réponse courte. Les fragments voisins du même intervenant sont ensuite fusionnés jusqu’à 45 secondes, avec une nouvelle ligne uniquement après un changement réel, un silence de plus d’une seconde ou la limite de lisibilité. Le fichier `__brut.txt` conserve toujours la segmentation ASR non diarizée.

## Modèles et accélération

Les caches existants sont découverts en lecture seule :

- `%USERPROFILE%\.cache\whisper`
- `%USERPROFILE%\.cache\huggingface\hub`
- `%LOCALAPPDATA%\TranscriptPro\models`

Les poids ne sont ni déplacés ni recopiés. Le modèle par défaut est `large-v3-turbo`. Pour les machines modestes, `small` ou `medium` réduit la mémoire requise. Le mode automatique utilise CUDA/float16 uniquement si CTranslate2 détecte un périphérique **et** si les DLL CUDA/cuDNN requises sont chargeables ; sinon il utilise CPU/int8. Une demande CUDA explicite ne bascule jamais silencieusement vers le CPU.

## Données et isolation

Emplacements Windows par défaut :

- base V12 : `%LOCALAPPDATA%\TranscriptPro\data\v12\projects-v12.db`
- réglages : `%APPDATA%\TranscriptPro\settings.json`
- modèles gérés : `%LOCALAPPDATA%\TranscriptPro\models`
- journaux : `%LOCALAPPDATA%\TranscriptPro\logs`
- temporaires : `%LOCALAPPDATA%\TranscriptPro\tmp`

`TRANSCRIPTPRO_HOME` remplace tous ces emplacements pour un test isolé ou un mode portable volontaire. Les sorties sont, par défaut, créées à côté du média source avec un nom non destructif.

## Migration d’un historique existant

L’import est opt-in, additif et idempotent. La source SQLite est ouverte en lecture seule et reste inchangée :

```powershell
.\.venv\Scripts\python.exe scripts\migrate_legacy.py --source ..\..\.transcript
.\.venv\Scripts\python.exe scripts\migrate_legacy.py --source ..\..\.transcript --execute
```

La première commande inventorie seulement ; la seconde importe. Les anciens travaux dont la langue était `auto` sont marqués comme nécessitant une confirmation FR/EN avant toute reprise.

## Vérification

```powershell
.\verifier_v12.ps1
.\verifier_v12.ps1 -RealAudio
```

La première commande exécute les tests automatisés et un démarrage court de l’interface. `-RealAudio` ajoute une inférence Faster-Whisper réelle sur un WAV généré localement. La QA visuelle se trouve dans `design-qa.md`.

## Mise à jour et retour arrière

Chaque livraison doit être installée dans un nouveau dossier `versions/<version>`. Ne pas remplacer `12.3.0`. Les données externes restent partagées uniquement via leurs schémas versionnés ; les anciens lanceurs restent intacts.

Pour revenir en arrière, fermer V12 et relancer l’ancien lanceur. Pour un retour arrière totalement isolé, définir `TRANSCRIPTPRO_HOME` vers un autre dossier avant le lancement. Ne jamais supprimer la base ou les modèles pour désinstaller seulement le code.

## Limites connues de 12.3.0

- La file traite un fichier à la fois afin de stabiliser mémoire et GPU.
- La diarisation locale est indicative ; des voix très proches, du chevauchement ou un son dégradé réduisent sa précision.
- Le microphone dépend du périphérique d’entrée Windows et de l’autorisation système. Le texte progressif a une latence habituelle d’environ cinq à dix secondes selon le modèle et le matériel ; la transcription complète à l’arrêt reste la version de référence.
- FFmpeg doit être accessible dans le `PATH` pour les formats vidéo et les fichiers longs.
- Les fichiers jusqu’à 2 h 30 sont découpés en segments temporaires ; l’espace disque libre doit être supérieur à la taille du média et de ses WAV intermédiaires.
- OpenAI Whisper est un moteur de compatibilité optionnel, pas le chemin principal.
- CTranslate2 est verrouillé sur la branche Windows 4.4. CUDA 12.8, cuDNN 8 et la RTX 3080 ont été validés par une inférence réelle. Au démarrage, l’indicateur inférieur affiche la carte détectée ou les DLL manquantes ; le mode automatique revient au CPU si le runtime CUDA est incomplet.

## Architecture et licences

Les paramètres d’un lot sont figés dans un `JobSpec` immuable. L’interface ne charge pas les modèles : un worker `multiprocessing` séparé gère FFmpeg, ASR, diarisation et exports, avec événements structurés et annulation coopérative.

Voir `docs/archives/ARCHITECTURE_CIBLE_V12.md`, `docs/archives/LICENCES_V12.md` et `THIRD_PARTY_NOTICES.md` à la racine du dépôt. PySide6 impose le respect de la LGPL ; FFmpeg et les modèles possèdent leurs propres conditions de redistribution.
