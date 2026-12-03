# Spécification fonctionnelle cible — Transcript 12.0.0

## Périmètre de la première version

### Inclus

- importer un ou plusieurs fichiers WAV, MP3, M4A, MP4, FLAC, WEBM ou MKV;
- choisir explicitement français ou anglais;
- transcrire localement avec Faster-Whisper ou OpenAI Whisper;
- exécuter sur CPU ou NVIDIA/CUDA selon un choix explicite/compatible;
- traiter séquentiellement des médias jusqu'à 2 h 30 sans charger tout le PCM dans l'interface;
- afficher une progression par fichier, une file complète et l'étape courante;
- annuler une tâche en attente ou active;
- reprendre depuis des checkpoints compatibles;
- conserver le résultat brut séparément du résultat corrigé;
- horodater les segments et, lorsque demandé ou nécessaire à la diarisation, les mots;
- séparer et renommer les intervenants;
- corriger le texte et réexporter;
- exporter en TXT par défaut, ainsi qu'en DOCX, PDF et CSV;
- enregistrer le microphone avec une file bornée, aperçu indicatif et transcription finale;
- retrouver l'historique local et les artefacts;
- découvrir et réutiliser les caches de modèles existants sans les déplacer.

### Reporté

- macOS et Linux;
- comptes, synchronisation et collaboration;
- services de transcription cloud;
- Parakeet, Canary et Voxtral en mode officiellement supporté;
- mise à jour automatique silencieuse;
- identification biométrique garantie d'un locuteur.

## Règles de gestion

1. Une tâche reçoit un `JobSpec` immuable au clic de lancement. Les changements de réglages suivants ne la modifient pas.
2. La langue est obligatoirement `fr` ou `en`.
3. Un modèle absent n'est téléchargé qu'après action explicite et affichage de sa taille/source.
4. Un modèle incompatible est refusé avant mise en file avec une cause et une action corrective.
5. Un seul worker lourd s'exécute par défaut afin de limiter RAM et VRAM.
6. La source n'est jamais modifiée.
7. Un export existant n'est jamais écrasé sans confirmation; un suffixe est créé.
8. Le TXT brut reste disponible même si le résultat corrigé est exporté dans d'autres formats.
9. Les données historiques sont importées par copie dans une base V12; la source reste intacte.
10. Aucun texte transcrit, chemin source ou profil vocal n'est envoyé sur le réseau.

## Critères d'acceptation essentiels

- Ajouter trois fichiers puis modifier les réglages n'altère pas les tâches déjà lancées.
- Une tâche active n'empêche jamais de naviguer, sélectionner ou fermer proprement l'interface.
- Une erreur moteur, modèle, FFmpeg, espace disque ou export identifie le fichier et la correction attendue.
- Une reprise ne rappelle pas le moteur pour les blocs déjà validés.
- Les quatre exports proviennent du même document canonique et conservent l'ordre, les intervenants et les timestamps.
- Deux versions configurées avec le même cache résolvent exactement le même chemin de poids.
- Aucun poids, préférence, log ou projet n'est écrit sous `versions/12.0.0/`.
- Une installation V12 et sa migration ne changent ni les dates ni les tailles des caches et bases historiques.
- L'UI couvre les états vide, prêt, en attente, actif, annulation, erreur et terminé.

