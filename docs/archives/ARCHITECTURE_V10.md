# Architecture V10

`src/transcription_app/domain` contient les modèles et algorithmes purs. `application` orchestre une file unique et transmet les événements par callback thread-safe. `infrastructure` contient les moteurs, SQLite et les exports atomiques. `ui` ne fait que collecter les options, afficher les événements et déclencher l’orchestration.

Les traitements lourds sont exécutés dans un `ThreadPoolExecutor`. Chaque tâche est persistée dans SQLite avant et après chaque étape. Les exports écrivent d'abord un fichier `.tmp`, puis le remplacent atomiquement. Les moteurs implémentent le protocole `TranscriptionEngine`, ce qui permet d'ajouter Faster-Whisper ou une API distante sans modifier l'UI.

Sous Windows, `auto` privilégie Faster-Whisper/CTranslate2. Les réglages
`whisper` et `openai-whisper` sélectionnent explicitement OpenAI Whisper avec
PyTorch. Lorsque CUDA est disponible, l'inférence reste exécutée sur le GPU en
FP16. Les kernels Triton ne concernent que l'alignement des timestamps mot à
mot : s'ils sont absents, Whisper utilise son implémentation compatible, plus
lente, sans repasser l'inférence sur le CPU.

## V10.1 : qualité et intervenants

Le profil `Precision` règle explicitement beam search, VAD, timestamps de mots,
continuité du contexte et vocabulaire personnalisé. `WhisperEngine` réutilise
le modèle en mémoire pour les fichiers multiples et privilégie Faster-Whisper
quand il est disponible.

La diarisation est exécutée après la transcription, dans une étape dédiée. Elle
associe un segment à une voix (`SPEAKER_00`, etc.) mais ne transforme pas cette
voix en identité certaine. Les renommages manuels sont marqués comme tels et
restent distincts du résultat brut.

## V10.1.1 : reprise et corrections

Chaque tâche conserve désormais `raw_segments`, `segments` et `output_paths`
séparément. Un checkpoint est écrit juste après l'inférence : si la diarisation
ou l'export échoue, la reprise ne recharge pas le modèle et ne retranscrit pas
l'audio. L'historique SQLite est restauré au démarrage. Les corrections de
texte et d'intervenant sont persistées et peuvent être réexportées sans modifier
la transcription brute.

## V10.1.2 : diarisation alignée sur les mots

La segmentation Whisper n'est plus utilisée comme unité de diarisation. Des
empreintes vocales sont calculées quatre fois par seconde, regroupées puis
lissées en tours de parole. Les timestamps de mots retournés par Whisper sont
ensuite alignés sur ces tours. Si une phrase contient un changement de voix,
elle est scindée à une frontière de mot ; sans timestamps de mots, elle reste
entière afin d'éviter une coupure textuelle arbitraire.

## V10.1.3 : maîtrise mémoire de la diarisation

La piste audio est décodée par FFmpeg en mono 16 kHz, ce qui évite le repli
obsolète SoundFile/audioread pour les fichiers M4A. Resemblyzer est exécuté sur
CPU afin de ne pas concurrencer Faster-Whisper sur les GPU de 8 à 12 Gio. Les
empreintes sont produites par blocs de cinq minutes avec deux secondes de
chevauchement, puis regroupées globalement. Une réunion longue ne crée donc plus
un tenseur CUDA proportionnel à sa durée totale.

## V10.1.5 : incertitude et chronologie

Le prétraitement V10 interdit la suppression temporelle des silences afin que
les timestamps restent alignés sur le média original. La confiance combine les
log-probabilités, la probabilité de silence, le taux de compression, les
probabilités de mots et des anomalies lexicales simples. Les tours très courts
restent présents et sont signalés comme incertains au lieu d'être absorbés par
le locuteur voisin.

## V10.2 : chaîne adaptative

Les enregistrements longs sont découpés en blocs chevauchants. Chaque bloc reçoit
le contexte métier, les participants, le glossaire et la fin du bloc précédent ;
les doublons de frontière sont ensuite retirés. Une seconde passe retranscrit au
maximum les 12 segments les moins fiables et conserve les deux hypothèses. Cette
étape dispose d'un budget global de dix minutes et abandonne un extrait après
90 secondes sans invalider la transcription principale.

L'analyse stéréo mesure la corrélation et le rapport d'énergie entre les deux
canaux. Lorsque les pistes sont réellement distinctes, elles sont transcrites
séparément puis fusionnées en supprimant uniquement les doublons de repisse. Les
paroles simultanées différentes sont conservées.

### Garde-fou contre les hallucinations répétitives

Faster-Whisper n'hérite plus automatiquement du texte précédent entre ses
segments ; la continuité utile est transmise uniquement entre les blocs longs.
Des pénalités de répétition et des seuils de silence/compression sont appliqués.
Si quatre hypothèses presque identiques se prolongent malgré tout pendant plus
de huit secondes, la version corrigée les remplace par un passage unique à
retranscrire. Les hypothèses originales restent intactes dans `raw_segments`.
