# Guide utilisateur — Transcript 13

Transcript transcrit vos enregistrements (réunions, entretiens, dictaphone) sur votre
PC, sans rien envoyer sur Internet, sépare les personnes qui parlent et vous aide à
relire le texte en écoutant l'audio.

## 1. Avant la première transcription

1. **Réglages › Transcription** : choisissez la langue, le profil **Prudent** (le plus
   fiable) et le modèle.
2. **Réglages › Intervenants** : si le modèle de séparation des voix n'est pas encore
   installé, suivez les trois étapes affichées (une seule fois).
3. **Vocabulaire** : ajoutez les sigles, noms de projets et noms propres qui reviennent
   (« HLDD », « Nexus »…). Ils sont mieux orthographiés ensuite.
4. **Participants et nombre de voix** : si vous savez combien de personnes parlent,
   indiquez-le. C'est le réglage qui améliore le plus la séparation des voix.

## 2. Transcrire

1. Page **Transcrire** › **Ajouter des fichiers** (Ctrl+O).
2. **Démarrer la file**. Chaque fichier passe par six étapes visibles : décodage,
   repérage de la parole, transcription, seconde passe, séparation des voix, exports.
3. Vous pouvez ajouter d'autres fichiers pendant le traitement : ils sont pris à la
   suite, sans recharger le modèle.
4. Le bouton × d'un fichier en attente le retire ; sur le fichier en cours, il propose
   de l'annuler. « Vider la file » ne touche jamais au fichier en cours.

Les fichiers sont écrits à côté du média :

| Fichier | Quand |
|---|---|
| `nom__brut.txt` | dès la fin de la transcription, avant la séparation des voix |
| `nom.txt` (+ DOCX, PDF, CSV selon les réglages) | à la fin du traitement |
| `nom__voix.*` | après « Relancer la séparation des voix » |
| `nom__corrige.*` et `nom__reference.json` | après « Enregistrer les corrections » |

Les fichiers d'origine ne sont jamais modifiés.

## 3. Relire et corriger

Ouvrez la relecture à la fin du traitement ou depuis l'**Historique**.

**Écouter**

| Raccourci | Action |
|---|---|
| Clic sur l'heure ou Ctrl+Entrée | écouter le passage |
| Ctrl+Espace | lecture / pause |
| Ctrl+← / Ctrl+→ | reculer / avancer de 5 s |
| Clic sur la frise colorée | aller à cet instant |

**Corriger**

| Raccourci | Action |
|---|---|
| F3 | passage « à vérifier » suivant (boucle corrigée, audio difficile, mots peu sûrs, voix incertaine) |
| Double-clic ou F2 | corriger le texte |
| Clic sur l'intervenant | changer la voix du passage |
| Clic droit | attribuer à une voix, fusionner des passages, couper un passage |
| Ctrl+Z / Ctrl+Y | annuler / rétablir (200 étapes) |
| Ctrl+S | enregistrer les corrections et exporter |

**Panneau des voix** (bouton « Voix » sur les petits écrans)

- **Renommer…** : remplace « Intervenant 1 » par le nom de la personne partout.
- **Fusionner…** : quand une même personne a été coupée en deux voix.
- **Nouvelle voix…** : quand deux personnes ont été confondues.
- **Mémoriser…** : retient l'empreinte de la voix ; la personne sera reconnue
  automatiquement dans les prochaines transcriptions.
- **Relancer la séparation des voix…** : refait seulement la séparation, sans
  retranscrire (quelques minutes au lieu de la durée complète). Utile si le nombre
  de voix est faux ou si la séparation avait échoué. Choisissez le nombre de personnes
  ou « Détection automatique ». Si la relance échoue, le résultat précédent est conservé.

## 4. Quand quelque chose ne va pas

L'application affiche ce qui s'est passé et ce qu'il faut faire. **Détails techniques**
montre la trace complète ; **Copier le rapport** la met dans le presse-papiers pour la
transmettre.

| Message | À faire |
|---|---|
| Bibliothèques NVIDIA incompatibles | Relancer l'application ; sinon matériel « CPU » dans Réglages en attendant |
| Mémoire de la carte graphique saturée | Fermer jeux, navigateur, montage vidéo ; sinon modèle plus léger ou Faster-Whisper |
| Carte graphique indisponible | Mettre à jour le pilote NVIDIA, redémarrer |
| FFmpeg introuvable | Réinstaller l'application |
| Fichier illisible | Vérifier qu'il se lit en entier dans un lecteur ; le convertir en MP3/WAV |
| Fichier introuvable | Rebrancher le disque ou ajouter de nouveau le fichier |
| Modèle manquant | Réglages : installer ou choisir un modèle |
| Disque plein / Accès refusé | Libérer de la place ; fermer le fichier dans Word ; changer le dossier de sortie |

Si la séparation des voix échoue, la transcription n'est pas perdue : elle s'ouvre
sans intervenants, avec un avertissement, et « Relancer la séparation des voix »
permet de réessayer.

## 5. Petits écrans

La fenêtre s'utilise dès 1000 × 640. En dessous de 1280 px de large, la barre de
navigation ne garde que les icônes (Alt+1 à Alt+5 restent actifs) et les réglages du
lot s'ouvrent avec le bouton « Réglages du lot ».

## 6. Où sont mes données ?

- Historique : `%LOCALAPPDATA%\TranscriptPro\data\v13\projects-v13.db`
- Réglages et voix mémorisées : `%APPDATA%\TranscriptPro\`
- Modèles : `%LOCALAPPDATA%\TranscriptPro\models\` et les caches Whisper existants

Rien n'est envoyé sur Internet pendant la transcription.
