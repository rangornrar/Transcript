# Empaquetage commercial de Transcript V13

État au 29 novembre 2026. Ce document n'est pas un avis juridique : faites valider le CLUF
(`packaging/CLUF.txt`) et la stratégie de licence avant toute vente.

## Verdict licences

Aucune dépendance de la V13 n'interdit une vente en logiciel fermé. Trois obligations :

| Composant | Licence | Ce qu'on fait |
|---|---|---|
| Modèle pyannote `speaker-diarization-community-1` | CC-BY-4.0 | Livré dans l'app (plus de jeton Hugging Face côté client), attribution dans les mentions |
| PySide6 / Qt, shiboken6 | LGPL v3 | Build en mode dossier (DLL remplaçables), mentions + lien vers les sources, clause du CLUF |
| FFmpeg | LGPL v2.1+ si compilé sans GPL | Variante BtbN `lgpl-shared` ; le build refuse tout FFmpeg `--enable-gpl` / `--enable-nonfree` |
| soxr (via librosa/Resemblyzer) | LGPL-2.1+ | Paquet Python non modifié, livré tel quel : texte de licence fourni |
| certifi, tqdm | MPL-2.0 | Non modifiés : texte de licence fourni |
| Whisper, Faster-Whisper, CTranslate2, pyannote.audio, PyTorch, numpy… | MIT / BSD / Apache | Notices conservées |

L'inventaire exact (130 paquets, versions installées) est régénéré par
`scripts/generate_third_party_notices.py` dans `THIRD_PARTY_NOTICES.md` et `licenses/`.
Il s'affiche dans l'app : Réglages › À propos › Licences et mentions.

Points encore ouverts :

1. Cinq paquets n'embarquent pas leur texte de licence (ctranslate2, flatbuffers, onnxruntime,
   primePy, tokenizers) : licence connue (MIT/Apache), texte à ajouter à la main dans `licenses/`.
2. Poids `pretrained.pt` de Resemblyzer (méthode V9.5) : licence du poids non explicite.
   À clarifier, ou désactiver la méthode V9.5 dans la version commerciale.
3. Voix mémorisées : une empreinte vocale servant à identifier une personne est une donnée
   biométrique au sens du RGPD. Prévoir consentement, durée de conservation et suppression.
4. Brevets de codecs (AAC, H.264…) : FFmpeg ne sert qu'à décoder ; à valider selon les marchés.

## Ce qui a changé dans le code

- `transcript_v13/bundle.py` : trouve les ressources livrées (FFmpeg, modèle pyannote,
  mentions) à côté de l'exécutable. Sans effet en développement.
- `AppConfig.pyannote_dir` : modèle téléchargé par l'utilisateur s'il existe, sinon modèle livré.
- `presentation/app.py` et le processus de travail : FFmpeg livré placé en tête du PATH
  (+ `add_dll_directory` pour torchcodec).
- `run_v13.py` : `multiprocessing.freeze_support()`, indispensable une fois figé.
- Réglages : carte « À propos » et fenêtre « Licences et mentions ».
- `scripts/diagnostic_v13.py` : signale le FFmpeg et le modèle livrés.

## Construire

Prérequis : `.venv` installé par `installer_v13.ps1`, modèle pyannote déjà téléchargé une fois
sur le poste, [Inno Setup](https://jrsoftware.org/isinfo.php) pour l'installateur.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\build_v13.ps1 -Installateur
```

Le script : télécharge et vérifie FFmpeg LGPL → copie le modèle pyannote → régénère les
licences → lance les tests → PyInstaller (`packaging/transcript_v13.spec`) → contrôle la
distribution → Inno Setup (`packaging/transcript_v13.iss`). Options : `-SansPyannote`,
`-FfmpegZip`, `-PyannoteSource`, `-Signer -CertThumbprint …`.

Résultat : `dist\Transcript\` (dossier portable) et `dist\installer\Transcript-13.0.2-setup.exe`.

## Premier build : points à valider sur le PC

Le build n'a pas encore été exécuté. Les risques connus avec PyInstaller sur cette pile :

- modules chargés dynamiquement par pyannote/lightning (ajouter à `hiddenimports` si une
  `ModuleNotFoundError` apparaît au lancement de `dist\Transcript\Transcript.exe`) ;
- processus de travail en mode `spawn` : vérifier qu'une transcription complète et la
  transcription micro démarrent sans ouvrir une deuxième fenêtre ;
- torchcodec ↔ FFmpeg 8 : si pyannote signale que torchcodec ne charge pas, prendre la
  variante `n7.1 lgpl-shared` (`-FfmpegUrl`).

Test d'acceptation conseillé : sur une machine propre (ou un compte Windows neuf), sans
Python ni FFmpeg installés, installer le setup, couper le réseau après le premier téléchargement
du modèle Whisper, transcrire un fichier avec diarisation pyannote.

## Taille et modèles Whisper

La distribution CUDA pèse plusieurs Go (PyTorch + bibliothèques NVIDIA + pyannote).
Les modèles Whisper (MIT, publics, sans jeton) ne sont pas embarqués : ils se téléchargent au
premier usage, comme aujourd'hui. Pour une version 100 % hors ligne, les ajouter dans `models/`.
Une variante CPU (installateur `-Cpu`) réduirait fortement la taille pour les PC sans NVIDIA.

## Avant de vendre

1. Faire valider le CLUF et compléter les mentions de l'éditeur.
2. Certificat de signature de code (sinon SmartScreen bloque l'installateur).
3. Clés de licence / activation et canal de mises à jour.
4. Politique de confidentialité (traitement local, aucune télémétrie, voix mémorisées).
