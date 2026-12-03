"""Inventorie ou importe une base historique sans modifier sa source."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

VERSION_ROOT = Path(__file__).resolve().parents[1]
SRC = VERSION_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from transcript_v13.paths import resolve_paths
from transcript_v13.persistence.legacy import LegacyMigrator
from transcript_v13.persistence.sqlite_store import V12Store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Dossier .transcript historique")
    parser.add_argument("--execute", action="store_true", help="Effectuer l'import additif")
    args = parser.parse_args()

    paths = resolve_paths()
    paths.ensure_runtime_dirs()
    store = V12Store(paths.database)
    migrator = LegacyMigrator(args.source, store)
    inventory = migrator.inventory()
    print(f"Source : {inventory.root}")
    print(f"Base : {inventory.database or 'absente'}")
    print(f"Travaux détectés : {inventory.job_count}")
    print(f"Réglages : {inventory.settings or 'absents'}")
    print(f"Profils de voix : {inventory.speaker_profiles or 'absents'}")
    if not args.execute:
        print("Inventaire uniquement. Relancez avec --execute pour importer.")
        return 0
    report = migrator.migrate()
    print(
        "Import terminé : "
        f"{report.imported_jobs} travaux, {report.skipped_jobs} déjà présents, "
        f"{report.failed_jobs} échecs, {report.imported_artifacts} artefacts."
    )
    return 1 if report.failed_jobs else 0


if __name__ == "__main__":
    raise SystemExit(main())
