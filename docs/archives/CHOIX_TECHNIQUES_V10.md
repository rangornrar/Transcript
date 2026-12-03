# Choix techniques V10

## Tkinter/ttk

- Problème : changer de toolkit augmenterait le risque d'installation Windows.
- Options : conserver CustomTkinter, migrer vers Qt, rester sur ttk.
- Choix : ttk standard avec style centralisé, car disponible avec Python et suffisant pour une UI desktop accessible.
- Risques : rendu moins riche ; compensé par une hiérarchie et des tokens sobres.

## SQLite

- Problème : les JSON ne suffisent pas pour la reprise et l'historique.
- Choix : SQLite sans dépendance externe, avec payload versionné et remplacement progressif.
- Conséquence : base locale durable, exportable et testable.

## Moteur optionnel

- Problème : un environnement propre ne possède pas forcément Whisper ou CUDA.
- Choix : import tardif et message d'installation explicite.
- Risque : la transcription n'est pas disponible sans extra, mais le tableau de bord démarre sans trace Python brute.
