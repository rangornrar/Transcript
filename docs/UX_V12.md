# Parcours UX — Transcript 12.0.0

## Premier lancement

1. Vérification de Python/runtime empaqueté, FFmpeg, répertoire de données, espace disque et droits d'écriture.
2. Inventaire en lecture seule des caches Whisper/Hugging Face existants.
3. Proposition de les utiliser à leur emplacement actuel ou de choisir un répertoire commun; aucun déplacement automatique.
4. Présentation éventuelle d'une migration historique avec source et nombre de projets.
5. Arrivée sur l'état vide « Transcrire ».

## Ajouter et configurer

1. Ajouter des fichiers par bouton ou glisser-déposer.
2. Afficher durée, format, taille et validation immédiate.
3. Choisir français/anglais et un profil simple : Précis, Équilibré ou Rapide.
4. Afficher en résumé le moteur, le modèle, le matériel, la diarisation et les formats.
5. Déplier les options avancées uniquement si nécessaire.
6. Lancer; les choix deviennent le snapshot immuable des tâches.

## Suivre un lot

- La tâche active occupe la zone principale : fichier, phase, pourcentage, durée écoulée et message utile.
- La liste présente chaque fichier, son état et sa progression.
- Les actions d'annulation et de réorganisation sont locales à une ligne.
- L'estimation restante n'est affichée que si elle est suffisamment fondée; sinon le texte indique « estimation en apprentissage ».
- La fin d'une tâche active « Voir le résultat » et déclenche une notification non intrusive.

## Annuler et fermer

- Annulation douce entre blocs en premier lieu.
- Si le moteur ne répond pas, l'utilisateur peut arrêter le worker après un avertissement sur le bloc courant.
- La fermeture pendant un travail propose : rester, annuler et fermer, ou fermer après le bloc courant.

## Relire et corriger

- Résultat structuré par interventions avec timestamp et confiance.
- Filtre des passages à vérifier et explication de la cause.
- Édition multi-ligne avec contexte, lecture du passage et annuler/rétablir.
- Renommage/fusion des voix séparé de l'identification certaine d'une personne.
- Les corrections sont persistées mais ne remplacent jamais le brut.

## Exporter

- TXT coché par défaut; DOCX, PDF et CSV disponibles.
- Dossier source par défaut, modifiable globalement ou par tâche.
- Aperçu du nom final et avertissement avant tout remplacement.
- Confirmation locale avec boutons « Ouvrir le fichier » et « Ouvrir le dossier ».

## Microphone

- Écran secondaire clairement identifié comme aperçu temps réel indicatif.
- Choix du périphérique, niveau d'entrée et état d'enregistrement.
- WAV final conservé; la transcription finale repasse par le pipeline normal.
- Perte de périphérique, silence et saturation de file sont distingués.

## Accessibilité

- Information jamais transmise uniquement par la couleur.
- Navigation clavier complète, focus visible, libellés accessibles et tailles adaptées au zoom Windows.
- Actions impossibles réellement désactivées avec raison accessible.
- Aucun conseil essentiel uniquement dans un tooltip au survol.

