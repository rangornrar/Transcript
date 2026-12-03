# Proposition : ranger les anciennes versions (à valider par Patrick)

État au 3 décembre 2026. **Rien n'a été déplacé** à part les documents de conception
V10–V12 (voir § 3). Ce qui suit est une proposition ; elle ne s'applique qu'après accord.

## 1. Constat

La racine `code/` mélange cinq générations :

| Génération | Fichiers à la racine | Encore utilisée ? |
|---|---|---|
| V8 – V9.5 (Tkinter, script unique) | `transcript_pro_v8.py` … `transcript_pro_v9_5.py`, `transcript_pro_diarization.py`, `lancer_v9_3*.bat` … `lancer_v9_5*.bat`, `settings_v9*.json`, `install_v9_3_diarization_local.ps1`, `requirements_v9_3_diarization_local.txt`, `offline_wheels_diarization/` | V9.5 = référence de la diarisation « classique », reprise dans la V13 |
| V10 / V11 (paquet `src/`) | `src/`, `tests_v10/`, `run_v10.py`, `lancer_v10.bat`, `lancer_v10_macos.command`, `pyproject.toml`, `settings.json`, `README.md`, `site/`, `shared/` | V11 = version de secours actuelle |
| V12.0 – V12.3 | `versions/12.*` | Non (remplacée par la V13) |
| V13 | `versions/13.0.0/`, `lancer_v13.bat` | Oui |

Un nouveau venu (ou un client) ne sait pas quoi lancer ; huit lanceurs `.bat` coexistent.

## 2. Arborescence proposée

```
code/
  lancer.bat                  → lance la V13 (remplace lancer_v13.bat, qui reste en alias)
  README.md                   → page d'accueil : V13, liens vers le guide et les archives
  versions/
    13.0.0/                   → application actuelle (inchangée)
  archives/
    v8-v9/                    → transcript_pro_v8…v9_5.py, lanceurs et réglages V9, wheels hors ligne
    v10-v11/                  → src/, tests_v10/, run_v10.py, lancer_v10*, pyproject.toml, site/, shared/
    v12/                      → versions/12.*
  docs/
    archives/                 → documents V10–V12 (déjà fait)
```

Points d'attention avant de déplacer :

1. **Données V11** : `.transcript/` et `settings.json` sont lus par la V11 relativement à
   la racine. Soit on les laisse en place, soit `lancer_v10.bat` est réécrit pour passer
   le chemin. La migration V13 (`scripts/migrate_legacy.py --source ..\..\.transcript`)
   devra pointer vers le nouvel emplacement.
2. **Environnements** : `venv/` (V9/V11) et `versions/13.0.0/.venv` contiennent des chemins
   absolus ; un dossier déplacé doit être réinstallé. Proposition : ne pas déplacer `venv/`,
   le supprimer seulement quand la V11 n'est plus utilisée.
3. **Historique git** : utiliser `git mv` pour garder l'historique de chaque fichier.
4. **Liens** : les README de `versions/12.*` pointent vers `../../docs/…` (déjà corrigés
   vers `docs/archives/`).

## 3. Déjà fait (sans risque)

Les documents de conception V10–V12 sont passés de `docs/` à `docs/archives/` (`git mv`),
et les liens du README racine et des README V12 ont été mis à jour. Aucun code n'a bougé.

## 4. Décisions attendues

| Question | Options | Recommandation |
|---|---|---|
| Garder la V11 lançable ? | oui / non | Oui jusqu'à la recette V13 sur vos fichiers réels (sprint 3) |
| Déplacer V8–V9.5 dans `archives/` | oui / non | Oui : seule la méthode V9.5 sert encore, et elle est intégrée à la V13 |
| Supprimer `versions/12.*` plutôt que les archiver | supprimer / archiver | Archiver (le code reste dans l'historique git de toute façon) |
| Un seul lanceur `lancer.bat` | oui / non | Oui, `lancer_v13.bat` gardé comme alias une version |
