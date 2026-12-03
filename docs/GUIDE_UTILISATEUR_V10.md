# Guide utilisateur V10

Lancer `python run_v10.py`, cliquer sur **Ajouter des fichiers**, choisir le moteur/modèle/langue, sélectionner les exports puis **Lancer la file**. La progression et les erreurs apparaissent dans la file et le journal. Les résultats sont écrits à côté de la source avec un suffixe si le fichier existe déjà.

Pour activer la transcription, installer l'extra : `pip install -e ".[whisper]"`. La V10 démarre sans moteur afin de permettre la configuration et la vérification de l'environnement.

Le profil **Precision** est recommandé pour les réunions, noms propres et
termes techniques. Ajoutez les noms ou acronymes dans le vocabulaire
personnalisé. Activez la diarisation uniquement si les voix doivent être
séparées : la page **Intervenants** permet ensuite de confirmer ou renommer
chaque voix détectée.
