# Spécification descriptive de l'application actuelle

Cette spécification décrit l'implémentation constatée au 2026-09-23. Elle ne constitue pas encore la spécification cible.

## Identité et périmètre

- Application desktop Python/Tkinter de transcription locale de médias et du microphone.
- Identité de version incohérente entre V10.2.4 et V11.0.0.
- Point d'entrée moderne : `run_v10.py` ou commande console `transcript-v11`.
- Systèmes visés par les documents : Windows et macOS; seul le code a été examiné, sans validation complète sur ces plateformes.

## Cas d'usage implémentés

### Transcrire un ou plusieurs fichiers

1. L'utilisateur sélectionne un ou plusieurs fichiers.
2. Il choisit moteur, modèle, langue, profil de qualité, traitement audio, diarisation, nombre de voix, seconde passe, reprise, contexte, participants, vocabulaire, canaux et formats.
3. Chaque fichier est soumis à une file mono-worker.
4. Le système prépare l'audio, transcrit, effectue éventuellement une seconde passe et une diarisation, puis exporte.
5. L'utilisateur consulte et corrige le résultat, renomme les voix et réexporte.

Formats proposés à l'import : WAV, MP3, M4A, MP4, FLAC, WEBM, MKV, ou tout fichier choisi manuellement. La compatibilité réelle dépend de FFmpeg et du backend.

### Transcrire le microphone

1. L'utilisateur démarre une capture mono 16 kHz.
2. Un aperçu est calculé par fenêtres de huit secondes.
3. À l'arrêt, le fichier complet est retranscrit.
4. TXT, JSON et SRT sont exportés automatiquement.

### Reprendre et corriger

- Les tâches et checkpoints sont persistés en SQLite.
- Un checkpoint brut peut éviter une nouvelle inférence.
- Texte et intervenant peuvent être corrigés; les modifications sont persistées.
- L'historique est rechargé au démarrage.

## Règles fonctionnelles observées

- Une seule tâche lourde est exécutée à la fois.
- Le brut est toujours exporté en TXT `__brut`.
- Les exports existants ne sont pas écrasés : un suffixe numérique est ajouté.
- Une tâche annulée conserve les données déjà persistées mais l'arrêt d'un appel natif peut être différé.
- La diarisation avancée nécessite des timestamps de mots; un ancien checkpoint sans ces données peut entraîner une retranscription.
- Les modèles alternatifs Parakeet/Canary/Voxtral ne sont pas diarizés dans l'UI actuelle.
- Les corrections de la base ne réécrivent pas automatiquement les fichiers exportés; l'utilisateur doit réexporter.

## Moteurs et modèles

| Famille | Backends observés | Modèles exposés | Particularités actuelles |
|---|---|---|---|
| Whisper | Faster-Whisper, OpenAI Whisper local, Auto | tiny, base, small, medium, turbo, large-v3, distil-large-v3 | Horodatage, qualité, chunks longs, CUDA automatique |
| Transformers | Transformers/NeMo | Parakeet TDT, Canary, Voxtral Mini | Un segment global, pas de diarisation UI, prise en charge des langues inégale |
| Voix | Resemblyzer + sklearn | modèle interne du paquet | CPU, profils persistants, enrôlement CLI |

Les poids sont actuellement découverts par les mécanismes implicites des bibliothèques, sans répertoire commun géré par l'application.

## Données et sorties

| Donnée | Emplacement actuel | Remarque |
|---|---|---|
| Préférences | `.transcript/settings.json` relatif au CWD | Écriture atomique; emplacement instable selon le lancement |
| Projets/checkpoints | `.transcript/projects.db` relatif au CWD | SQLite, contenu sensible en clair |
| Profils vocaux | `.transcript/speaker_profiles.json` relatif au CWD | Noms et empreintes locales |
| Exports | dossier choisi ou dossier du média | TXT, MD, REPORT/MD, JSON, CSV, SRT, VTT |
| Enregistrement micro | dossier choisi ou CWD | WAV conservé |
| Modèles Whisper | cache utilisateur par défaut | Modèles existants identifiés |
| Modèles Hugging Face | cache utilisateur par défaut | Plusieurs modèles ASR existants identifiés |

## États exposés

- En attente, préparation, transcription, séparation des voix, export, terminé, suspendu, annulé, erreur.
- L'état « suspendu » existe dans le domaine mais aucun parcours de pause n'est implémenté.
- La progression est pondérée par phases; l'indicateur global de l'écran file correspond en pratique au dernier événement reçu.

## Gestion des erreurs observée

- Disponibilité du moteur et de la diarisation vérifiée avant lancement.
- Source absente et exceptions du pipeline converties en état erreur et persistées.
- Settings illisibles : valeurs par défaut silencieuses.
- Erreur de persistence : annotation « sauvegarde à vérifier » lorsque possible.
- Pas de journal de diagnostic structuré persistant ni de rapport de crash.

## Exigences implicites dérivées de l'existant — à confirmer

Les éléments suivants sont des hypothèses, pas des décisions :

- usage prioritairement local et francophone;
- besoin de préserver les originaux et d'exporter à côté du média;
- intérêt pour de longs enregistrements, plusieurs intervenants et une machine CUDA;
- besoin d'un mode simple accompagné d'options avancées.

Ils doivent être confirmés avant la spécification cible.

## Écarts entre documentation et comportement

- Version V10/V10.2.4/V11 incohérente.
- Documentation affirmant un smoke test Tkinter absent de la suite.
- Migration annoncée des fichiers `settings_v9*.json`, mais `SettingsStore` ne lit que le fichier qui lui est explicitement donné.
- `max_parallel_jobs`, chunks, thème et langue UI décrits comme réglages mais non câblés à l'exécution.
- Guide de démarrage dépendant d'un environnement qui n'est pas reproductible dans l'état courant.

