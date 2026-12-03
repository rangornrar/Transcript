# Changelog

## 10.2.4 — 2026-07-29

- rétablissement du choix `whisper` comme alias explicite d'OpenAI Whisper ;
- configuration locale réglée sur `openai-whisper` avec inférence CUDA/FP16 ;
- affichage distinct de l'état CUDA et du mode d'alignement mot à mot ;
- conservation du repli d'alignement compatible lorsque Triton n'est pas installé ;
- suppression des avertissements Triton répétitifs sans masquer l'état réel dans l'interface.

## 10.2.3 — 2026-07-29

- migration de l'ancien moteur `whisper` vers le mode automatique optimisé ;
- sélection effective de Faster-Whisper/CTranslate2 avec CUDA sur Windows ;
- ajout d'un choix `openai-whisper` explicite réservé à la compatibilité ;
- suppression des barres de progression console et avertissements Triton répétitifs du backend historique ;
- correction immédiate du réglage local pour utiliser la RTX 3080 avec Faster-Whisper.

## 10.2.2 — 2026-07-23

- prévention des boucles Faster-Whisper avec contexte précédent désactivé et pénalité de répétition ;
- seuils explicites de silence, log-probabilité et compression pour couper les hallucinations ;
- détection des répétitions identiques qui se prolongent sur plus de huit secondes ;
- remplacement d'une cascade par un seul passage « à retranscrire », sans modifier le brut ;
- réparation automatique des anciens résultats touchés lors de leur prochain chargement ;
- exclusion de ces passages longs de la seconde passe courte et de l'attribution automatique d'une voix.

## 10.2.1 — 2026-07-23

- recherche FFmpeg instantanée dans les fichiers longs lors de la seconde passe ;
- progression continue à l'intérieur de chaque nouvelle hypothèse ;
- seconde passe limitée à 12 passages, dix minutes au total et 90 secondes par extrait ;
- conservation automatique de la transcription principale lorsqu'un extrait dépasse son délai ;
- récupération des traitements interrompus restés artificiellement actifs dans l'historique ;
- lissage acoustique des changements de voix parasites sans supprimer les vraies réponses courtes.

## 10.2.0 — 2026-07-23

- découpage des enregistrements longs avec chevauchement, continuité contextuelle et déduplication des frontières ;
- seconde passe locale limitée aux 12 passages les moins fiables, avec conservation des deux hypothèses ;
- budget maximal de dix minutes, limite de 90 secondes par passage et progression détaillée ;
- analyse des fichiers stéréo et transcription séparée lorsque les pistes sont réellement distinctes ;
- suppression des doublons dus à la repisse entre canaux sans supprimer les paroles simultanées ;
- ajout d'un contexte métier et des noms de participants au prompt local ;
- nouveaux réglages pour activer la seconde passe et contrôler la séparation stéréo ;
- export JSON complet des timestamps de mots, incertitudes, hypothèses et informations de locuteur.

## 10.1.5 — 2026-07-23

- préservation stricte de la chronologie originale pendant le prétraitement audio ;
- score d'incertitude enrichi avec probabilités acoustiques, silence, répétitions et débit ;
- conservation des interventions très courtes au lieu de leur fusion automatique ;
- absence d'attribution forcée d'un locuteur lorsqu'aucun tour de parole ne recouvre le mot ;
- filtre dédié aux passages à vérifier dans les résultats ;
- fusion réelle de deux identifiants de voix depuis l'écran Intervenants.

## 10.1.4 — 2026-07-23

- nouvelle interface claire et chaleureuse, avec une palette crème, bleu doux et corail ;
- suppression des onglets redondants au profit d'une navigation latérale unique ;
- hiérarchie des actions, libellés et textes d'aide rendus plus accessibles ;
- ajout d'états visuels colorés pour les traitements, erreurs et transcriptions terminées ;
- mise en évidence des segments dont le niveau de confiance mérite une vérification ;
- écrans Intervenants, Historique et Journaux allégés et harmonisés.

## 10.1.3 — 2026-07-23

- décodage audio/vidéo de la diarisation avec FFmpeg, sans avertissement SoundFile/audioread ;
- exécution de Resemblyzer sur CPU pour réserver la VRAM à Faster-Whisper ;
- calcul des empreintes vocales par blocs de cinq minutes avec chevauchement ;
- suppression du tenseur unique proportionnel à toute la durée de l'enregistrement ;
- reprise directe depuis le checkpoint de transcription après une erreur mémoire.

## 10.1.2 — 2026-07-23

- remplacement de l'attribution « un segment Whisper = une voix » ;
- calcul d'empreintes vocales toutes les 250 ms et lissage des changements isolés ;
- choix automatique amélioré de 1 à 10 intervenants, avec nombre imposable ;
- conservation des timestamps de mots Whisper ;
- découpage de la transcription aux frontières de mots lors d'un changement de voix ;
- conservation des phrases entières lorsque les timestamps de mots sont indisponibles.

## 10.1.1 — 2026-07-23

- correction de la sélection CUDA et affichage du backend réellement utilisé ;
- activation réelle du prétraitement audio prudent hérité de V9.5 ;
- conservation systématique de la transcription brute et checkpoint après inférence ;
- restauration de l'historique SQLite au démarrage ;
- ajout d'un éditeur de segments et de l'affectation manuelle des intervenants ;
- persistance et réexport des corrections ;
- correction de l'isolation du moteur pour chaque tâche soumise.

## 10.1.0 — 2026-07-23

- refonte de l'interface autour d'un parcours en quatre étapes, avec hiérarchie claire, file dédiée et espace de validation des intervenants ;
- ajout des profils de qualité Precision, Équilibré et Rapide ;
- priorité à Faster-Whisper avec repli Whisper local ;
- beam search, VAD, timestamps de mots, continuité inter-segments et vocabulaire personnalisé ;
- réintégration des exports Markdown et compte-rendu V9.5 ;
- réutilisation de la diarisation locale V9.5 via un adaptateur indépendant ;
- distinction explicite entre voix détectée et identité à confirmer.

## 10.0.0 — 2026-07-23

- ajout d'une architecture modulaire domaine/application/infrastructure/UI ;
- ajout d'une file de traitements thread-safe, annulation et persistence SQLite ;
- ajout des exports TXT, JSON, CSV, SRT et VTT atomiques ;
- ajout de la migration tolérante des préférences V9 ;
- ajout de tests unitaires V10 et documentation d'audit ;
- conservation de la base V9.5 comme référence pendant la migration des adaptateurs avancés.
