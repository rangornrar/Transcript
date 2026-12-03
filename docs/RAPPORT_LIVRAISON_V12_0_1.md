# Rapport de livraison — Transcript V12.0.1

Date : 23 septembre 2026  
Branche : `codex/audit-reconstruction`  
Répertoire isolé : `versions/12.0.1/`

## Correctif livré

La V12.0.0 affichait une étiquette GPU statique et son contrôle Windows ne savait pas enregistrer explicitement les répertoires de DLL CUDA. La V12.0.1 :

- découvre les installations CUDA 12 sous `Program Files` ;
- enregistre leurs dossiers `bin` avec `os.add_dll_directory` ;
- vérifie `cublas64_12.dll` et `cudnn_ops_infer64_8.dll` ;
- interroge CTranslate2 et `nvidia-smi` hors du thread graphique ;
- affiche le résultat réel dans le pied de page, avec détail accessible ;
- conserve le repli CPU si le runtime est incomplet.

La V12.0.0 n’a pas été modifiée.

## Validation exécutée

- environnement indépendant `versions/12.0.1/.venv` installé avec les versions verrouillées ;
- import du lanceur : `LAUNCH_IMPORT_OK 12.0.1 6.11.2` ;
- tests automatisés : **31 réussis** ;
- démarrage Qt : `SMOKE_UI_OK` ;
- inférence Faster-Whisper réelle : `REAL_AUDIO_OK device=cuda segments=1` ;
- GPU affiché : `NVIDIA GeForce RTX 3080` ;
- capture native : `versions/12.0.1/ui-gpu-status.png` ;
- contrôle visuel : aucun chevauchement ou déplacement de mise en page.

## Lancement

Utiliser `versions/12.0.1/lancer_v12.bat`. La 12.0.0 reste disponible pour retour arrière.
