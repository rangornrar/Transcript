# Audit V10

## État constaté

Le dépôt contient plusieurs itérations V8/V9. La référence la plus complète est `transcript_pro_v9_5.py` : environ 3 800 lignes qui regroupent Tkinter/CustomTkinter, configuration JSON, Whisper/OpenAI Whisper, Faster-Whisper, préparation audio, diarisation locale, exports et journalisation. Le dépôt de travail contient aussi un volume important de médias, logs et un `venv` local ; ces éléments ne doivent pas être nécessaires au lancement propre.

## Disponible / à préserver

- transcription locale Whisper et Faster-Whisper selon les dépendances installées ;
- sélection du moteur, modèle, langue et format ;
- traitement en arrière-plan, arrêt, analyse audio et diarisation locale présentes dans V9.5 ;
- exports texte, Markdown, rapport et sous-titres déjà présents dans la base historique ;
- préférences `settings*.json` migrées sans suppression ;
- site vitrine existant dans `site/`.

## Dette et risques

La V9.5 est monolithique : responsabilités métier et callbacks UI sont imbriqués, les erreurs sont hétérogènes, la reprise est un booléen sans checkpoint SQLite et les sorties sont écrites dans le dossier source. Les dépendances lourdes sont importées à l’exécution et les données de test réelles sont mêlées au code. La V10 ajoute des frontières testables et n’efface aucune donnée existante.

## Décision

La migration commence par une base V10 stdlib : domaine, orchestration, persistence, exports et UI séparés. Le moteur Whisper est optionnel ; l’ancien V9.5 reste disponible comme référence de compatibilité pendant la migration progressive.
