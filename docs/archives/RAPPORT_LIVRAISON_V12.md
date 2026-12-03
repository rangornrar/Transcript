# Rapport de livraison — Transcript V12.0.0

Date de validation : 23 septembre 2026  
Branche : `codex/audit-reconstruction`  
Code : `versions/12.0.0/`

## Résultat

La V12 est une application Windows native PySide6 utilisable depuis son environnement Python isolé. Aucune version historique n’a été modifiée. Les données, réglages et modèles sont extérieurs au code versionné. Le périmètre retenu est livré : file de fichiers, FR/EN explicites, Faster-Whisper local, diarisation locale, microphone, historique et exports TXT/DOCX/PDF/CSV.

## Contrôles réellement exécutés

- `pytest` : **30 tests réussis**.
- `pip check` : aucune dépendance cassée.
- Compilation Python de `src/` et `scripts/` : réussie.
- Imports réels : Faster-Whisper 1.2.1, CTranslate2 4.4.0, PyTorch 2.2.2 CPU, Resemblyzer 0.1.4 et sounddevice 0.5.6.
- Instanciation réelle de `VoiceEncoder` sur CPU : réussie.
- Découverte du cache partagé : 24 descripteurs détectés ; le snapshot Mobius `large-v3-turbo` existant est réutilisé sans copie.
- Chargement réel du modèle Faster-Whisper : réussi en CPU/int8.
- Inférence réelle sur un WAV 16 kHz généré localement : réussie en CPU (`REAL_INFERENCE_OK`, un segment).
- GPU : RTX 3080 détectée et chargement de modèle possible, mais l’inférence a identifié l’absence de `cublas64_12.dll` et `cudnn_ops_infer64_8.dll`. Le mode automatique vérifie désormais ces DLL et choisit CPU ; CUDA explicite échoue clairement.
- FFmpeg et FFprobe : présents dans `C:\temp\ffmpeg\bin`.
- Interface Qt native : démarrage/fermeture court réussi (`SMOKE_UI_OK`).
- Capture native à 1488 × 1058 et comparaison visuelle en trois passes : `design-qa.md`, résultat `passed`.
- Inventaire de migration en lecture seule : base historique saine détectée, 25 travaux et un fichier de réglages ; aucun import n’a été exécuté sans demande explicite.
- Exports : tests de création et de lecture TXT, CSV, DOCX et PDF réussis, avec nommage non destructif.
- Worker : file séquentielle, messages sérialisables et annulation coopérative testés dans un processus séparé.

## Points non affirmés comme validés

- Aucune transcription de 2 h 30 n’a été exécutée durant cette session ; le découpage FFmpeg est couvert par tests de logique et architecture, pas par un essai de cette durée.
- Aucun vrai microphone n’a été enregistré ; la pile et les cas de débordement/arrêt sont testés, mais le périphérique physique dépend de Windows.
- La diarisation sur une conversation réelle multi-intervenants n’a pas été mesurée ; l’encodeur se charge et l’alignement/clustering est testé.
- Aucun exécutable PyInstaller signé n’est livré en 12.0.0. La distribution retenue pour cette livraison est l’environnement `.venv` reproductible et le lanceur BAT. Un exécutable commercial exigera aussi une revue LGPL/FFmpeg, une signature de code et des essais sur machines Windows propres.

## Risques restants

- Le chemin CUDA dépend du runtime NVIDIA local. Sur la machine actuelle, l’absence de cuBLAS/cuDNN force correctement le CPU.
- Resemblyzer/WebRTCVAD utilise encore l’API dépréciée `pkg_resources`; `setuptools` est donc verrouillé sous 81.
- La précision de séparation des voix varie fortement avec bruit, chevauchement et proximité des timbres.
- Les poids de modèles et FFmpeg ont leurs propres licences/conditions ; voir `docs/archives/LICENCES_V12.md` avant toute commercialisation.

## Améliorations proposées après 12.0.0

1. Installer et valider un runtime CUDA/cuDNN compatible, puis ajouter un diagnostic GPU guidé dans l’interface.
2. Mesurer transcription et diarisation sur un corpus FR/EN représentatif de 30 min, 1 h et 2 h 30.
3. Produire un paquet Windows signé dans une nouvelle version, avec test sur machine propre et conformité LGPL/FFmpeg.
4. Ajouter l’édition structurée des intervenants et la fusion/scission visuelle des segments.
