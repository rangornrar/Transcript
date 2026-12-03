# Changelog

## 12.3.0 — 2026-10-08

- Diarisation Resemblyzer à 4 Hz, traitée par blocs de cinq minutes avec chevauchement.
- Filtrage local WebRTC VAD et RMS adaptatif sans suppression des silences de la chronologie.
- Clustering prudent, pénalisé contre la sur-segmentation et borné à 3000 empreintes pour les fichiers longs.
- Lissage A-B-A conditionné par la similarité vocale afin de préserver les réponses courtes réelles.
- Construction explicite des tours de parole et découpage des segments Whisper au niveau des mots.
- Tests de non-régression sur les mots, les silences, le clustering et les offsets multi-blocs.

## 12.2.3 — 2026-09-28

- Diarisation alimentée par les WAV PCM 16 kHz mono déjà préparés par FFmpeg.
- Lecture PCM native sans repli PySoundFile/audioread ni avertissement Librosa déprécié.
- Conservation des silences et des horodatages exacts entre les morceaux longs.
- Chargement silencieux du modèle vocal Resemblyzer sur CPU.

## 12.2.2 — 2026-09-28

- Couleurs de texte explicites dans le thème clair, y compris lorsque Windows utilise une palette sombre.
- Réduction des marges et réservation de hauteur pour le texte de l'état vide.

## 12.2.1 — 2026-09-28

- Polices Qt définies en points positifs pour éviter la réutilisation d'une taille de point égale à -1.
- Tailles équivalentes au thème précédent à 96 DPI (18 px = 13,5 pt).

## 12.2.0 — 2026-09-25

- Lissage temporel des fenêtres vocales isolées de type `A → B → A`.
- Confirmation d’un nouveau locuteur par durée, sauf après un silence net.
- Suppression des micro-tours parasites continus contenant seulement quelques mots.
- Fusion des fragments ASR voisins appartenant au même intervenant.
- Paragraphes bornés à 45 secondes pour préserver la lisibilité des exports.
- Conservation inchangée de la transcription brute avant diarisation.

## 12.1.0 — 2026-09-25

- Enregistrement WAV et transcription micro progressive simultanés.
- Modèle ASR conservé dans un processus dédié pendant toute la prise de son.
- Affichage horodaté des phrases en direct, avec langue française ou anglaise imposée.
- File audio bornée : la capture et l’écriture du WAV ne sont jamais bloquées par l’ASR.
- À l’arrêt, vidage des derniers blocs puis lancement automatique d’une transcription complète et des exports.

## 12.0.1 — 2026-09-23

- Enregistrement explicite des répertoires DLL CUDA 12 sous Windows.
- Vérification de `cublas64_12.dll`, `cudnn_ops_infer64_8.dll` et du périphérique CTranslate2.
- Détection du nom de la carte via `nvidia-smi`.
- Remplacement de l’étiquette GPU statique par un état réel, asynchrone et accessible.
- Validation d’une inférence Faster-Whisper réelle sur RTX 3080 (`device=cuda`).

## 12.0.0 — 2026-09-23

- Reconstruction native PySide6 isolée des versions historiques.
- File séquentielle avec worker séparé, progression structurée et annulation.
- Faster-Whisper principal et OpenAI Whisper optionnel.
- Français/anglais explicites, sans détection automatique.
- Traitement fichiers longs par segments FFmpeg.
- Diarisation locale, horodatages, confiance et profils de voix optionnels.
- Enregistrement microphone local.
- Exports TXT brut/structuré, DOCX, PDF et CSV atomiques et non destructifs.
- Historique SQLite V12 et migration historique opt-in en lecture seule.
- Découverte des caches de modèles existants sans déplacement des poids.
- Interface conforme à la direction visuelle sélectionnée et QA documentée.
