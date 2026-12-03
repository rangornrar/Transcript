# Mentions et licences des composants tiers

Transcript utilise les composants libres suivants. Leur présence ne modifie pas la
licence de Transcript lui-même. Les textes complets des licences sont dans le dossier
`licenses/` livré avec l'application.

*Inventaire généré automatiquement le 2026-11-29 par `scripts/generate_third_party_notices.py`.*

## Composants hors paquets Python

### Modèle de diarisation pyannote `speaker-diarization-community-1`

- Auteurs : Hervé Bredin et l'équipe pyannote.audio / pyannoteAI.
- Source : https://huggingface.co/pyannote/speaker-diarization-community-1
- Licence : Creative Commons Attribution 4.0 International (CC-BY-4.0),
  https://creativecommons.org/licenses/by/4.0/legalcode
- Modifications : aucune. Les poids, `config.yaml` et les sous-modèles
  (segmentation, embedding, PLDA) sont redistribués à l'identique.
- Le pipeline intègre des composants WeSpeaker et VBx, couverts par la même attribution.

### Modèles de transcription Whisper

- OpenAI Whisper (large-v3, large-v3-turbo et variantes), © OpenAI, licence MIT,
  https://github.com/openai/whisper
- Conversions CTranslate2 utilisées par Faster-Whisper, licence MIT :
  `Systran/faster-whisper-large-v3`, `Systran/faster-distil-whisper-large-v3`,
  `dropbox-dash/faster-whisper-large-v3-turbo`.
- Silero VAD (fourni avec faster-whisper), © Silero Team, licence MIT.

### FFmpeg

- Ce logiciel utilise des bibliothèques du projet FFmpeg (https://ffmpeg.org),
  distribuées sous licence GNU LGPL v2.1 ou ultérieure, dans une version compilée
  sans composant GPL.
- FFmpeg est livré sous forme d'exécutables et de DLL séparés, que l'utilisateur
  peut remplacer par sa propre version compatible.
- Le code source exact de la version livrée est disponible sur demande, ou à
  l'adresse indiquée dans `licenses/ffmpeg/`.

### Qt for Python (PySide6) et Qt

- © The Qt Company Ltd. Utilisés selon les termes de la GNU LGPL v3.
- Les bibliothèques Qt et PySide6 sont livrées sous forme de fichiers séparés et
  non modifiés ; elles peuvent être remplacées par une version compatible.
- Code source : https://code.qt.io/cgit/pyside/pyside-setup.git/ et
  https://download.qt.io/official_releases/qt/

### Bibliothèques NVIDIA (CUDA, cuDNN, cuBLAS…)

- Livrées avec PyTorch (index CUDA 12.8), © NVIDIA Corporation, redistribuées selon
  les licences NVIDIA applicables aux bibliothèques redistribuables.

## Paquets Python

| Paquet | Version | Licence | Projet |
|---|---|---|---|
| aiohappyeyeballs | 2.7.1 | PSF-2.0 | https://github.com/aio-libs/aiohappyeyeballs |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | https://github.com/aio-libs/aiohttp |
| aiosignal | 1.4.0 | Apache 2.0 | https://github.com/aio-libs/aiosignal |
| alembic | 1.20.1 | MIT | https://alembic.sqlalchemy.org |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| asteroid-filterbanks | 0.4.0 | MIT | https://github.com/asteroid-team/asteroid-filterbanks |
| attrs | 26.1.0 | MIT | https://www.attrs.org/ |
| audioread | 3.1.0 | MIT | https://github.com/beetbox/audioread |
| av | 18.1.0 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| certifi | 2026.10.23 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| charset-normalizer | 3.5.2 | MIT | https://github.com/jawah/charset_normalizer |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| cloudpickle | 3.1.3 | BSD-3-Clause | https://github.com/cloudpipe/cloudpickle |
| colorama | 0.4.6 | BSD License | https://github.com/tartley/colorama |
| colorlog | 6.12.0 | MIT License | https://github.com/borntyping/python-colorlog |
| contourpy | 1.3.3 | BSD 3-Clause License | https://github.com/contourpy/contourpy |
| ctranslate2 | 4.9.0 | MIT | https://opennmt.net |
| cycler | 0.12.1 | Copyright (c) 2015, matplotlib project | https://matplotlib.org/cycler/ |
| decorator | 5.3.1 | BSD-2-Clause |  |
| einops | 0.8.2 | MIT | https://github.com/arogozhnikov/einops |
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper |
| filelock | 4.2.4 | MIT | https://github.com/tox-dev/py-filelock |
| flatbuffers | 25.12.19 | Apache 2.0 | https://google.github.io/flatbuffers/ |
| fonttools | 4.68.0 | MIT | http://github.com/fonttools/fonttools |
| frozenlist | 1.8.0 | Apache-2.0 | https://github.com/aio-libs/frozenlist |
| fsspec | 2026.9.0 | BSD-3-Clause | https://github.com/fsspec/filesystem_spec |
| googleapis-common-protos | 1.76.0 | Apache-2.0 | https://github.com/googleapis/google-cloud-python/tree/main/packages/googleapis-common-protos |
| grpcio | 1.85.3 | Apache-2.0 | https://grpc.io |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| hf-xet | 1.8.0 | Apache-2.0 | https://github.com/huggingface/xet-core |
| httpcore2 | 2.16.2 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| httpx2 | 2.16.2 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| huggingface_hub | 2.4.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| idna | 3.20 | BSD-3-Clause | https://github.com/kjd/idna |
| Jinja2 | 3.1.6 | BSD License | https://github.com/pallets/jinja/ |
| joblib | 1.6.0 | BSD-3-Clause | https://joblib.readthedocs.io |
| julius | 0.2.8 | MIT License | https://github.com/adefossez/julius |
| kiwisolver | 1.5.1 | BSD-3-Clause | https://github.com/nucleic/kiwi |
| lazy-loader | 0.6 | BSD-3-Clause | https://github.com/scientific-python/lazy-loader |
| librosa | 0.11.0 | ISC | https://librosa.org |
| lightning | 2.6.6 | Apache-2.0 | https://github.com/Lightning-AI/lightning |
| lightning-utilities | 0.15.3 | Apache-2.0 | https://github.com/Lightning-AI/utilities |
| llvmlite | 0.50.0 | BSD-2-Clause | http://llvmlite.readthedocs.io |
| lxml | 6.1.3 | BSD-3-Clause | https://lxml.de/ |
| Mako | 1.4.3 | MIT | https://www.makotemplates.org/ |
| markdown-it-py | 4.3.0 | MIT License | https://github.com/executablebooks/markdown-it-py |
| MarkupSafe | 3.0.3 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| matplotlib | 3.11.2 | Python Software Foundation License | https://matplotlib.org |
| mdurl | 0.1.2 | MIT License | https://github.com/executablebooks/mdurl |
| more-itertools | 11.2.1 | MIT | https://github.com/more-itertools/more-itertools |
| mpmath | 1.3.0 | BSD | http://mpmath.org/ |
| msgpack | 1.2.4 | Apache-2.0 | https://msgpack.org/ |
| multidict | 7.2.1 | Apache-2.0 | https://github.com/aio-libs/multidict |
| narwhals | 2.29.0 | MIT | https://github.com/narwhals-dev/narwhals |
| networkx | 3.6.1 | BSD-3-Clause | https://networkx.org/ |
| numba | 0.68.1 | BSD | https://numba.pydata.org |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| onnxruntime | 1.32.0 | MIT License | https://onnxruntime.ai |
| openai-whisper | 20250625 | MIT | https://github.com/openai/whisper |
| opentelemetry-api | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api |
| opentelemetry-exporter-http-transport | 0.66b2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-http-transport |
| opentelemetry-exporter-otlp | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-otlp |
| opentelemetry-exporter-otlp-common | 0.66b2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-otlp-common |
| opentelemetry-exporter-otlp-proto-common | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-otlp-proto-common |
| opentelemetry-exporter-otlp-proto-grpc | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-otlp-proto-grpc |
| opentelemetry-exporter-otlp-proto-http | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/exporter/opentelemetry-exporter-otlp-proto-http |
| opentelemetry-proto | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-proto |
| opentelemetry-sdk | 1.45.2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-sdk |
| opentelemetry-semantic-conventions | 0.66b2 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-semantic-conventions |
| optuna | 5.1.0 | MIT License | https://optuna.org/ |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pandas | 3.1.1 | BSD-3-Clause | https://pandas.pydata.org |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org |
| platformdirs | 4.14.7 | MIT | https://github.com/tox-dev/platformdirs |
| pooch | 1.9.0 | BSD-3-Clause | https://github.com/fatiando/pooch |
| primePy | 1.3 | MIT | https://github.com/janaindrajit/primePy |
| propcache | 0.5.4 | Apache-2.0 | https://github.com/aio-libs/propcache |
| protobuf | 7.36.2 | 3-Clause BSD License | https://developers.google.com/protocol-buffers/ |
| pyannote-audio | 4.0.4 | MIT |  |
| pyannote-core | 6.1.0 | MIT |  |
| pyannote-database | 6.3.0 | MIT |  |
| pyannote-metrics | 4.2.0 | MIT |  |
| pyannote-pipeline | 4.1.0 | MIT |  |
| pyannoteai-sdk | 0.4.0 | MIT |  |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| Pygments | 2.21.0 | BSD-2-Clause | https://pygments.org |
| pyparsing | 3.3.3 | MIT | https://github.com/pyparsing/pyparsing/ |
| PySide6 | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| PySide6_Addons | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| PySide6_Essentials | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| PySide6_Pdf | 6.12.0.140 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| PySide6_WebEngine | 6.12.0.140 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| python-dateutil | 4.0.0 | BSD-3-Clause | https://github.com/dateutil/dateutil |
| python-docx | 1.2.0 | MIT | https://github.com/python-openxml/python-docx |
| pytorch-lightning | 2.6.6 | Apache-2.0 | https://github.com/Lightning-AI/lightning |
| pytorch-metric-learning | 2.9.0 | MIT | https://github.com/KevinMusgrave/pytorch-metric-learning |
| PyYAML | 6.0.3 | MIT | https://pyyaml.org/ |
| regex | 2026.11.19 | Apache-2.0 AND CNRI-Python | https://github.com/mrabarnett/mrab-regex |
| reportlab | 5.1.0 | BSD License | https://www.reportlab.com/ |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| Resemblyzer | 0.1.4 | Apache-2.0 | https://github.com/resemble-ai/Resemblyzer |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich |
| safetensors | 0.8.0 | Apache-2.0 | https://github.com/huggingface/safetensors |
| scikit-learn | 1.9.1 | BSD-3-Clause | https://scikit-learn.org |
| scipy | 1.17.1 | BSD License | https://scipy.org/ |
| shiboken6 | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| sortedcontainers | 2.4.0 | Apache 2.0 | http://www.grantjenks.com/docs/sortedcontainers/ |
| sounddevice | 0.5.6 | MIT | https://github.com/spatialaudio/python-sounddevice/ |
| soundfile | 0.14.0 | BSD 3-Clause License | https://github.com/bastibe/python-soundfile |
| soxr | 1.1.0 | LGPL-2.1-or-later | https://github.com/dofuuz/python-soxr |
| SQLAlchemy | 2.1.9 | MIT | https://www.sqlalchemy.org |
| sympy | 1.14.0 | BSD | https://sympy.org |
| threadpoolctl | 3.8.0 | BSD-3-Clause | https://github.com/joblib/threadpoolctl |
| tiktoken | 0.14.0 | MIT License | https://github.com/openai/tiktoken |
| tokenizers | 0.23.3 | Apache-2.0 | https://github.com/huggingface/tokenizers |
| torch | 2.10.0+cu128 | BSD-3-Clause | https://pytorch.org |
| torch-audiomentations | 0.12.0 | MIT | https://github.com/asteroid-team/torch-audiomentations |
| torch_pitch_shift | 1.2.5 | MIT License | https://github.com/KentoNishi/torch-pitch-shift |
| torchaudio | 2.10.0+cu128 | BSD License | https://github.com/pytorch/audio |
| torchcodec | 0.10.0 | BSD 3-Clause License | https://github.com/pytorch/torchcodec |
| torchmetrics | 1.9.0 | Apache-2.0 | https://github.com/Lightning-AI/torchmetrics |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | https://tqdm.github.io |
| truststore | 0.10.5 | MIT | https://github.com/sethmlarson/truststore |
| typing | 3.7.4.3 | PSF | https://docs.python.org/3/library/typing.html |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| tzdata | 2026.6 | Apache-2.0 | https://github.com/python/tzdata |
| urllib3 | 2.8.0 | MIT | https://github.com/urllib3/urllib3 |
| webrtcvad | 2.0.10 | MIT | https://github.com/wiseman/py-webrtcvad |
| yarl | 1.25.1 | Apache-2.0 | https://github.com/aio-libs/yarl |
