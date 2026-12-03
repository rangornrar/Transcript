"""Persistence et import historique V12."""

from .legacy import LegacyInventory, LegacyMigrationReport, LegacyMigrator
from .sqlite_store import V12Store

__all__ = ["LegacyInventory", "LegacyMigrationReport", "LegacyMigrator", "V12Store"]

