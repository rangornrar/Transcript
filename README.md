# Transcript V11.0.0

> **Version actuelle : Transcript 13** — voir [`versions/13.0.0/README.md`](versions/13.0.0/README.md)
> et le [guide utilisateur](versions/13.0.0/docs/GUIDE_UTILISATEUR_V13.md) ; lanceur `lancer_v13.bat`.
> Cette page décrit la V11, conservée comme version de secours. Documents V10–V12 :
> [`docs/archives/`](docs/archives/).

Application desktop Python/Tkinter pour transcrire des fichiers audio et vidéo localement, avec CUDA, découpage longue durée, seconde passe ciblée, séparation intelligente des canaux et des intervenants, corrections persistées, exports UTF-8 et reprise depuis checkpoint.

## Démarrage rapide

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[whisper,transformers]"
.\.venv\Scripts\python.exe scripts\check_environment.py
.\.venv\Scripts\python.exe run_v10.py
```

Le mode **Direct micro** nécessite en plus :

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[whisper,live]"
```

Il enregistre le microphone dans un WAV en continu, affiche la transcription
par fenêtres de huit secondes et retranscrit le fichier complet à l'arrêt.

Ou lancer `lancer_v10.bat` sous Windows. Les réglages et projets sont enregistrés dans `.transcript/`. Les médias historiques et les scripts V9 restent préservés pendant la migration.

Sur macOS, après avoir installé les dépendances, ouvrez `lancer_v10_macos.command`
depuis le Finder (clic droit > **Ouvrir** au premier lancement), ou exécutez :

```zsh
chmod +x lancer_v10_macos.command
./lancer_v10_macos.command
```

## Développement

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
```

Voir [le guide d'installation](docs/archives/GUIDE_INSTALLATION_V10.md), [l'audit](docs/archives/AUDIT_V10.md) et [l'architecture](docs/archives/ARCHITECTURE_V10.md).

Parakeet et Voxtral téléchargent leurs poids depuis Hugging Face au premier
lancement. Canary est une option expérimentale qui nécessite NeMo, dont le
runtime est principalement orienté Linux et n'est pas installé automatiquement
sous Windows.
## Évaluer la diarisation

Pour comparer un export JSON à une référence RTTM annotée :

```powershell
python scripts/evaluate_diarization.py reference.rttm resultat.json
```

L'outil affiche le DER ainsi que ses trois composantes : paroles manquées,
fausses détections et confusion entre locuteurs. Les labels sont remappés
automatiquement et un collar de 250 ms est appliqué aux frontières annotées.

## Profils vocaux persistants

Pour enrôler un locuteur, utilisez un extrait où il est seul :

```powershell
python scripts/enroll_speaker.py Alice extrait-alice.wav
```

Les profils sont enregistrés dans `.transcript/speaker_profiles.json` et sont
automatiquement utilisés lors des prochaines diaristations.

## Repères de maintenance

Les commandes de développement se lancent depuis la racine de ce dépôt.

- [Documentation du projet](docs/).
- [Sources du site associé](site/).
- Le lanceur local `lancer_v13.bat` utilise les sources de `versions/13.0.0` ; les autres sous-dossiers `versions` conservent les états historiques.

Sur le poste de travail, les copies des distributions identifiées sont rangées dans `../Versions`, à côté du dépôt. Leur index précise leur origine et leur statut ; les instantanés de sources restent dans le dépôt.
