# Tests V10

Les tests de `tests_v10/` couvrent configuration, migration V9, timestamps,
fusion de segments, renommage d'intervenants, exports UTF-8 atomiques,
round-trip des projets SQLite, conservation du brut, reprise depuis checkpoint
et orchestration avec moteur factice. Ils n'appellent aucun modèle et restent
exécutables hors réseau.

Le démarrage Tkinter est aussi vérifié par un smoke test séparé. Le GPU est
contrôlé avec PyTorch et CTranslate2 ; une transcription longue réelle n'est
pas incluse dans la suite automatisée afin de ne pas télécharger de modèle.
