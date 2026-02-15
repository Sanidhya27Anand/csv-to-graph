"""
Context Versioning (Phase 4).
Tracks context versions for audit trail.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class ContextVersioning:
    """Tracks context build history."""

    def __init__(self):
        self.history_dir = config.CONTEXT_CACHE_DIR / "history"
        self.history_dir.mkdir(parents=True, exist_ok=True)

    def save(self, context: Dict[str, Any]) -> str:
        """Save a context version and return the version string."""
        version = context.get("schemaVersion", datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S"))

        record = {
            "version": version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tokenEstimate": context.get("tokenEstimate", {}),
            "schemaLabels": context.get("schema", {}).get("labels", []),
            "ontologyClassCount": context.get("ontology", {}).get("classCount", 0),
            "buildTime": context.get("metadata", {}).get("buildTime", 0),
        }

        filepath = self.history_dir / f"{version}.json"
        filepath.write_text(json.dumps(record, indent=2))

        logger.info("Context version saved: %s", version)
        return version

    def list_versions(self, limit: int = 20) -> List[Dict[str, Any]]:
        """List available context versions."""
        files = sorted(self.history_dir.glob("v*.json"), reverse=True)[:limit]
        return [json.loads(f.read_text()) for f in files]
