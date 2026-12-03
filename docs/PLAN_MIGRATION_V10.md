# Plan de migration V10

1. Installer et valider la base V10 sans toucher aux médias ni aux scripts V9.
2. Importer les préférences V9 (`model_size`, `use_diarization`, `language`) vers `AppSettings`.
3. Ajouter un importeur des sorties texte historiques vers des projets SQLite.
4. Brancher Faster-Whisper et la préparation audio de V9.5 derrière les protocoles V10.
5. Migrer la diarisation et l'éditeur de segments par étapes, avec tests de caractérisation.
6. Lorsque les parcours V10 sont validés, remplacer les lanceurs V9 par des lanceurs qui appellent `run_v10.py`.

Aucune suppression automatique n'est effectuée. La base V10 utilise `.transcript/projects.db` et les fichiers historiques restent dans leurs emplacements.
