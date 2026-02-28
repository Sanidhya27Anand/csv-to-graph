"""
Schema Versioning (Phase 2).
Stores and retrieves versioned schema snapshots as JSON files.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class SchemaVersioning:
    """Manages versioned schema snapshots on disk."""

    def __init__(self, storage_dir: Path = None):
        self.storage_dir = storage_dir or config.SCHEMA_SNAPSHOTS_DIR
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def save_snapshot(self, snapshot: Dict[str, Any], version: str = None) -> str:
        """
        Save a schema snapshot to disk.

        Args:
            snapshot: Schema snapshot dict from SchemaDetector.
            version: Optional version string. Auto-generated if None.

        Returns:
            Version string.
        """
        if version is None:
            version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")

        record = {
            "version": version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "snapshot": snapshot,
        }

        filepath = self.storage_dir / f"{version}.json"
        filepath.write_text(json.dumps(record, indent=2, default=str))

        logger.info("Schema snapshot saved: %s", version)
        return version

    def get_latest(self) -> Optional[Dict[str, Any]]:
        """Get the most recent schema snapshot."""
        files = sorted(self.storage_dir.glob("v*.json"), reverse=True)
        if not files:
            return None

        return json.loads(files[0].read_text())

    def get_version(self, version: str) -> Optional[Dict[str, Any]]:
        """Get a specific version."""
        filepath = self.storage_dir / f"{version}.json"
        if filepath.exists():
            return json.loads(filepath.read_text())
        return None

    def list_versions(self, limit: int = 20) -> List[Dict[str, str]]:
        """List available versions (newest first)."""
        files = sorted(self.storage_dir.glob("v*.json"), reverse=True)[:limit]
        versions = []
        for f in files:
            data = json.loads(f.read_text())
            versions.append({
                "version": data.get("version", f.stem),
                "timestamp": data.get("timestamp", ""),
                "totalLabels": data.get("snapshot", {}).get("totalLabels", 0),
                "totalNodes": data.get("snapshot", {}).get("totalNodes", 0),
            })
        return versions

    def get_previous(self) -> Optional[Dict[str, Any]]:
        """Get the second most recent snapshot (for diffing)."""
        files = sorted(self.storage_dir.glob("v*.json"), reverse=True)
        if len(files) < 2:
            return None
        return json.loads(files[1].read_text())
