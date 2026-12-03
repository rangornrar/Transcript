# Licences et redistribution — état V12

Vérification documentaire au 2026-09-23. Ceci ne constitue pas un avis juridique.

| Composant | Licence annoncée | Point d'attention |
|---|---|---|
| CPython | PSF-2.0 | conserver licence et notices |
| PySide6 / Qt | LGPLv3/GPLv3 ou commerciale | liaison dynamique, remplacement des DLL, source Qt exacte et EULA compatibles, ou licence commerciale |
| Faster-Whisper | MIT | conserver la notice |
| CTranslate2 | MIT | inventorier aussi les bibliothèques natives du wheel |
| OpenAI Whisper code et poids | MIT | conserver la notice |
| PyTorch | BSD-3-Clause | conserver LICENSE/NOTICE et attributions embarquées |
| FFmpeg | LGPL-2.1+ par défaut | dépend du build; GPL si `--enable-gpl`, non redistribuable si `--enable-nonfree`; brevets codecs séparés |
| python-docx | MIT | conserver la notice |
| ReportLab | BSD-3-Clause | ne pas confondre avec extensions commerciales/GPL |
| Resemblyzer | Apache-2.0 | clarifier explicitement la licence du poids `pretrained.pt` avant vente |
| scikit-learn | BSD-3-Clause | inventorier les bibliothèques du wheel |

Modèles Faster-Whisper Systran consultés : MIT. L'alias `turbo` peut pointer vers `dropbox-dash/faster-whisper-large-v3-turbo`, également annoncé MIT, et doit être attribué comme tiers distinct.

## Sources primaires

- Python : <https://docs.python.org/3/license.html>
- Qt/PySide6 : <https://doc.qt.io/qtforpython-6/> et <https://www.qt.io/development/open-source-lgpl-obligations>
- Faster-Whisper : <https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE>
- CTranslate2 : <https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE>
- OpenAI Whisper : <https://github.com/openai/whisper>
- PyTorch : <https://github.com/pytorch/pytorch/blob/main/LICENSE>
- FFmpeg : <https://ffmpeg.org/legal.html>
- python-docx : <https://github.com/python-openxml/python-docx>
- ReportLab : <https://docs.reportlab.com/developerfaqs/#licensing>
- Resemblyzer : <https://github.com/resemble-ai/Resemblyzer>
- scikit-learn : <https://github.com/scikit-learn/scikit-learn/blob/main/COPYING>

## Vérifications restantes avant vente

1. Audit LGPL de l'installateur PySide6 ou acquisition d'une licence Qt commerciale.
2. Validation du build FFmpeg exact et des brevets codecs sur les marchés visés.
3. SBOM des wheels, DLL CUDA/cuDNN, MKL/oneDNN/OpenMP et polices réellement distribuées.
4. Confirmation de la licence du poids Resemblyzer.
5. Revue RGPD/biométrie des profils vocaux et de leur rétention.
