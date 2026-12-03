# Changelog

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
