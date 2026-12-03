# Audit de Transcript V13

Date : 2 décembre 2026 · Périmètre : `code/versions/13.0.0` (application en usage) et le dépôt `code/`.
Méthode : lecture du code, exécution des 62 tests et de mesures hors écran sur une copie (Linux, Python 3.13, Qt
en mode « offscreen »), inventaire du dépôt et des dossiers sur le PC. **L'application n'a pas été lancée sur le
PC Windows / RTX 3080 pour cet audit** : les constats d'exécution réelle s'appuient sur les captures et erreurs
remontées par l'utilisateur les 23 novembre et 2 décembre.

## Synthèse

1. **La version utilisée n'est pas versionnée.** Toute la V13 (et les V10 à V12) est hors Git : 31 éléments non
   suivis, branche active `codex/audit-reconstruction` dont le dernier commit date du 10 février 2026, aucune CI.
   Les seules sauvegardes sont des archives manuelles dans `.claude_tmp`. Un disque perdu ou une mauvaise
   manipulation efface le produit.
2. **Un défaut bloquant est encore présent : « Une file est déjà active »** dès qu'on ajoute un fichier après un
   premier lot (`controller.py:134`). Le correctif 13.0.3 du 2 décembre n'a pas été appliqué.
3. **Une erreur en fin de traitement fait perdre toute la transcription.** Le résultat n'est enregistré qu'à la toute
   fin ; un échec pendant la séparation des voix (cas réel du 23 novembre, à 78 %) oblige à tout refaire. Sur un
   fichier de 2 h, c'est une demi-heure de calcul perdue.
4. **La qualité n'est pas encore démontrée.** Le banc d'essai WER/DER existe mais aucun résultat n'est présent dans
   le projet ; c'est pourtant l'argument central face aux concurrents gratuits.
5. **La distribution commerciale est préparée mais jamais construite** : scripts PyInstaller et Inno Setup présents,
   PyInstaller non installé dans `.venv`, aucun paquet dans `Versions/`, pas de certificat de signature.

**Recommandation :** sécuriser d'abord (Git, CI, correctif de la file, reprise après erreur), mesurer ensuite la
qualité sur tes enregistrements, et seulement après construire et tester l'installateur.

## Constats

Gravité : **B** bloquant · **I** important · **C** confort. Effort : S (< ½ j), M (½ à 2 j), L (> 2 j).
Nature : *défaut* observé, *risque* à confirmer, *préférence*.

| N° | Axe | Constat | Preuve | Effet | Gravité | Effort | Action proposée | Vérification |
|---|---|---|---|---|---|---|---|---|
| 1 | Pilotage / données | *Défaut.* V10 à V13 hors Git, pas de dépôt à jour sur GitHub | `git status` : 31 non suivis ; dernier commit 2026-02-10 ; branche `codex/audit-reconstruction` | Aucun historique ni retour arrière ; risque de perte totale | B | S | Branche `v13`, `.gitignore` (venv, vendor, modèles), commit initial, push | `git log` montre la V13 ; dépôt GitHub à jour |
| 2 | Fonctionnel | *Défaut.* Ajouter un fichier après un lot est refusé | `controller.py:134` ; capture du 2 décembre | Il faut relancer l'application à chaque nouveau fichier | B | S | Appliquer le correctif 13.0.3 (worker réutilisé, file conservée, × = annuler) | Tests `test_files_added_after_a_batch…` et `test_engine_change_while_busy…` verts |
| 3 | Sûreté des données | *Défaut.* Aucun point de reprise : la transcription n'est enregistrée qu'à la fin | `pipeline.py:91` (`run` renvoie tout d'un bloc) ; `worker.py:442` (`job_failed` sans résultat partiel) ; incident du 23/11 | Erreur de diarisation ou d'export = calcul ASR perdu | I | M | Sauvegarder le brut ASR avant la diarisation ; en cas d'échec, garder le brut et proposer « Relancer la séparation des voix » | Test : diariseur qui lève une exception → résultat brut présent et relance possible |
| 4 | Qualité produit | *Risque.* Qualité non mesurée (WER/DER) | Aucun `__reference.json` ni rapport `__comparaison` dans le projet | Choix du moteur et argument commercial non étayés | I | M (dont 20 min de relecture utilisateur) | Corriger un extrait de 10 min, lancer `compare_engines.py`, consigner dans `docs/VALIDATION.md` | Rapport HTML daté avec WER/DER par configuration |
| 5 | Construction et CI | *Défaut.* Aucune CI ; tests jamais exécutés automatiquement sous Windows | Pas de `.github/` ; 62 tests verts seulement sur copie Linux | Régressions découvertes par l'utilisateur (cuDNN, file) | I | M | GitHub Actions `windows-latest`, Python 3.11, CPU : tests + démarrage de l'UI avec capture | Badge vert, capture relue |
| 6 | Construction | *Défaut.* Version du produit définie à 4 endroits différents | `pyproject.toml:7` 13.0.0 · `app.py:625` 13.0.1 · `main_window.py:535` 13.0.1 · `transcript_v13.iss:5` 13.0.2 | Impossible de savoir quelle version tourne ou est livrée | I | S | Une seule source (`pyproject`) lue par `importlib.metadata` ; l'`.iss` reçoit la version du script de build | Test : la version affichée = version du paquet |
| 7 | Distribution | *Défaut.* Installateur jamais construit ni testé | `docs/EMPAQUETAGE.md` (« Le build n'a pas encore été exécuté ») ; PyInstaller absent de `.venv` ; `Versions/INDEX.txt` vide | Rien à livrer à un client | I | L | Premier build, test sur compte Windows neuf sans Python ni FFmpeg, correction des imports cachés | Setup installé et transcription diarisée hors ligne sur machine propre |
| 8 | UX | *Défaut.* Les erreurs sont affichées brutes, en anglais technique | `app.py:215` affiche `str(event["error"])` (ex. « [WinError 127] … cudnn_engines_precompiled64_9.dll ») | L'utilisateur ne sait pas quoi faire | I | M | Traduire les erreurs connues (CUDA, VRAM, FFmpeg, fichier illisible, modèle absent) en message + action ; détails techniques repliables et copiables | Tests sur les messages ; capture de l'état erreur relue |
| 9 | Sûreté des données / UX | *Défaut.* Aucune annulation dans l'éditeur de relecture | Aucune pile d'annulation dans `review_editor.py` ; fusion, coupe et fusion de voix modifient immédiatement les données | Une fausse manipulation sur une longue relecture se corrige à la main | I | M | Ctrl+Z / Ctrl+Y sur texte, voix, fusion, coupe, renommage (pile d'au moins 50 actions) | Test : chaque action puis annulation rend l'état initial |
| 10 | Vie privée | *Risque.* Empreintes vocales enregistrées sans consentement ni durée de conservation | `speaker_profiles.json` (`paths.py:24`) et empreintes stockées dans chaque résultat ; `EMPAQUETAGE.md` point 3 | Donnée biométrique au sens du RGPD : obstacle à la vente aux professionnels | I (pour la vente) | M | Consentement explicite à la mémorisation, liste et suppression des voix, option « ne pas conserver les empreintes dans l'historique » | Parcours testé ; mention dans le CLUF et la doc |
| 11 | Licences | *Risque.* Points ouverts listés dans `EMPAQUETAGE.md` : 5 textes de licence manquants, poids Resemblyzer à la licence non explicite, brevets de codecs | `docs/EMPAQUETAGE.md` « Points encore ouverts » | Vente bloquée tant que non tranché | I (pour la vente) | S à M | Ajouter les textes ; désactiver la méthode V9.5 dans la version commerciale si la licence n'est pas clarifiée | Inventaire régénéré sans manque |
| 12 | Documentation | *Défaut.* Docs dispersées et périmées | `code/docs/` décrit V10/V12 ; pas de guide utilisateur V13 ; README V13 du 19/11 antérieur à l'interface et à l'empaquetage ; pas de suivi des sprints | Difficile de reprendre le projet ou de former un client | C | M | Guide utilisateur V13 (parcours, relecture, raccourcis), README à jour, `docs/projet/sprints.md`, archiver les docs V10–V12 | Liens vérifiés depuis le paquet |
| 13 | UX | *Défaut.* Fenêtre inutilisable sous 1100 × 720 px | `main_window.py:98` `setMinimumSize(1100, 720)` | Écrans 1024 px et grandes mises à l'échelle Windows (150 %) mal servis | C | M | Panneau latéral repliable et inspecteur escamotable sous 1280 px | Captures à 1024 × 768 et 1366 × 768 relues |
| 14 | Langues | *Préférence / risque commercial.* Interface uniquement en français, chaînes en dur | Textes dans `main_window.py`, `review_editor.py`, `app.py` | Pas de marché anglophone alors que l'anglais est transcrit | C | L | Seulement si la vente hors France est visée : catalogues Qt et test de parité | Test de parité des clés |
| 15 | Performance | *Mesure.* Chaque correction reconstruit tout le tableau de relecture | 1 100 passages : ouverture 0,30 s, changement de voix 0,32 s, renommage 0,32 s (mesure hors écran, Linux) ; `review_editor.py:629` appelé 8 fois | Léger temps de latence par action, probablement plus marqué sous Windows | C | M | Mise à jour de la seule ligne modifiée ; mesure sur le PC | Changement de voix < 50 ms sur 1 100 passages |
| 16 | Hygiène du dépôt | *Défaut.* 8 copies V12, scripts V8–V9.5, `venv` et roues hors ligne au milieu des sources ; lanceurs en double à la racine | Inventaire de `code/` et de la racine | Confusion sur ce qui est actif, sauvegardes lourdes | C | S | Archiver V8–V12 dans `archives/` (hors dépôt ou en tag Git), un seul lanceur | Arborescence documentée dans le README |
| 17 | Qualité du code | *Défaut mineur.* 29 avertissements d'analyse (27 imports après `sys.path` dans les scripts, 1 lambda assignée, 1 variable inutilisée `controller.py:83`) | `ruff --select E4,E7,E9,F` | Bruit qui masque les vrais avertissements | C | S | Corriger et activer ruff dans la CI | `ruff` sans avertissement |

Points vérifiés et satisfaisants : exports atomiques sans écrasement (`exporting.py:63-103`) ; jeton Hugging Face
non conservé ; télémétrie pyannote désactivée ; traitement dans un processus séparé de l'interface ; détection
GPU, téléchargements et finalisation micro hors du fil de l'interface ; test de contraste qui simule le mode
sombre de Windows ; 62 tests verts, dont pipeline complet avec moteur factice, alignement des voix et métriques.

Non vérifié : lancement réel sur le PC, comportement au lecteur d'écran, mise à l'échelle 150 %, consommation
mémoire et durée sur un fichier de 2 h, build PyInstaller.

## Plan d'action

Le détail des sprints est dans [`docs/projet/sprints.md`](projet/sprints.md).

| Sprint | Durée | Contenu | Constats |
|---|---|---|---|
| 1 — Sécuriser | 1 j | Git + CI, correctif de la file, version unique, avertissements | 1, 2, 5, 6, 17 |
| 2 — Ne plus perdre de travail | 2 j | Point de reprise avant diarisation, messages d'erreur utiles, annulation dans la relecture | 3, 8, 9 |
| 3 — Prouver la qualité | 1 j | Extrait de référence, comparaison des moteurs, choix du moteur par défaut | 4 |
| 4 — Livrer | 2–3 j | Premier installateur, test sur machine propre, licences, consentement voix | 7, 10, 11 |
| 5 — Confort | 2 j | Docs utilisateur, petites largeurs, performance de la relecture, nettoyage du dépôt | 12, 13, 15, 16 |
| Option | — | Interface anglaise, si la vente hors France est décidée | 14 |
