# Installation V10

## Windows

Depuis le dossier du projet :

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[whisper,transformers,dev]"
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe run_v10.py
```

Le moteur Whisper et FFmpeg sont optionnels au démarrage. Pour une installation CPU minimale, installer uniquement `pip install -e .`, puis ajouter l'extra `whisper` quand le modèle local est souhaité. Les paramètres et projets V10 sont stockés dans `.transcript/`.

Les poids de Parakeet et Voxtral ne sont pas téléchargés pendant l'installation
Python. Ils sont récupérés à la première transcription et conservés dans le
cache Hugging Face. Canary nécessite en plus `nemo_toolkit[asr]`, dont les
contraintes de version et de plateforme rendent l'installation Windows non
recommandée.

## Données existantes

Les fichiers `settings*.json` V9 sont lus sans écriture destructive et leurs champs connus sont convertis au premier chargement. Les médias et transcriptions historiques ne sont jamais supprimés par V10.
