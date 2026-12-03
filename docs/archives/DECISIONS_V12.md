# Décisions de cadrage — Transcript 12.0.0

Date de validation : 2026-09-23.

## Décisions utilisateur

- Produit personnel dans un premier temps, destiné à un utilisateur individuel.
- Windows 10/11 est la plateforme de la première version.
- CPU obligatoire; accélération NVIDIA/CUDA optionnelle, avec la RTX 3080 comme machine de validation prioritaire.
- Traitement local. Le réseau est autorisé uniquement pour une action explicite de téléchargement de modèle ou de mise à jour.
- Langues prises en charge : français et anglais, choisies explicitement; aucune détection automatique dans les nouveaux travaux.
- Durée maximale visée : 2 h 30; usage habituel de 30 à 60 minutes.
- Transcription complète : brut conservé, texte relisible/corrigeable, diarisation, horodatage par segment et par mot, indicateurs de confiance.
- TXT est l'export par défaut. DOCX, PDF et CSV sont également requis.
- Le microphone est une fonction complémentaire appréciable, incluse après le parcours fichier principal.
- Le produit regroupe les niveaux simple, complet et avancé dans une seule application progressive : interface simple par défaut, options avancées accessibles sans changer de produit.

## Direction visuelle retenue

La deuxième proposition, centrée sur la file et la progression, est la référence :

- `docs/archives/design/v12-selected-queue-direction.png`;
- navigation horizontale compacte;
- tâche active mise en avant;
- file lisible et séquentielle;
- paramètres et matériel visibles dans un inspecteur latéral;
- état « traitement local » permanent;
- actions dépendantes du contexte et désactivées quand elles ne sont pas disponibles.

Le visuel est une cible de hiérarchie et de densité, pas une promesse de temps restant précis avant qu'un historique suffisant permette de le calculer.

## Décisions techniques

- Nouvelle application sous `versions/12.0.0/`; aucune ancienne version n'est remplacée.
- Python 3.11 et PySide6 pour l'interface native Windows.
- Faster-Whisper comme moteur recommandé; OpenAI Whisper comme backend de compatibilité.
- Un worker lourd séparé de l'interface, file séquentielle et `JobSpec` immuable au lancement.
- Modèles et données utilisateur externes à `versions/` et configurables.
- Modèles Transformers expérimentaux reportés : leur implémentation actuelle ne fournit pas les timestamps et la diarisation exigés.
- Distribution future recommandée : PyInstaller `onedir`, pas `onefile`, afin de conserver des DLL remplaçables et un diagnostic compréhensible.

## Compromis et risques assumés

PySide6 a été retenu pour la qualité de l'éditeur, des tableaux, de l'accessibilité et du modèle/vue. Avant une vente, il faudra soit démontrer la conformité LGPLv3 complète du paquet distribué, soit acquérir une licence Qt commerciale. Tkinter reste une solution de repli moins risquée juridiquement si ce coût devient prioritaire.

