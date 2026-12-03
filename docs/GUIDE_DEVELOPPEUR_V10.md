# Guide développeur V10

Installer `pip install -e ".[dev]"`, exécuter `pytest`, puis lancer `python run_v10.py`. Les algorithmes purs sont dans `domain`; ajouter un moteur dans `infrastructure/transcription.py` en respectant le protocole. Ne jamais appeler Whisper depuis un callback Tkinter.
