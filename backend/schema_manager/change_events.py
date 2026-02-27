"""
Change Events (Phase 2).
Generates structured change events from schema diffs.
Events are consumed by the ontology updater and dashboard.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


class ChangeEventGenerator:
    """Generates change events from schema diffs."""

    def generate_events(self, diff: Dict[str, Any], version: str) -> List[Dict[str, Any]]:
        """
        Convert a schema diff into a list of change events.

        Args:
            diff: Output from SchemaDiffer.diff().
            version: Schema version that triggered the diff.

        Returns:
            List of change event dicts.
        """
        events = []
        timestamp = datetime.now(timezone.utc).isoformat()

        # New label events
        for label in diff.get("addedLabels", []):
            events.append({
                "id": f"EVT_{uuid.uuid4().hex[:8]}",
                "timestamp": timestamp,
                "type": "schema",
                "subType": "label_added",
                "status": "detected",
                "title": f"New Node Label: {label}",
                "description": f"New node type '{label}' detected in Neo4j",
                "changes": [{"type": "node", "label": label, "action": "added"}],
                "version": version,
            })

        # Removed label events
        for label in diff.get("removedLabels", []):
            events.append({
                "id": f"EVT_{uuid.uuid4().hex[:8]}",
                "timestamp": timestamp,
                "type": "schema",
                "subType": "label_removed",
                "status": "detected",
                "title": f"Label Removed: {label}",
                "description": f"Node type '{label}' no longer exists in Neo4j",
                "changes": [{"type": "node", "label": label, "action": "removed"}],
                "version": version,
            })

        # New relationship events
        for rel in diff.get("addedRelationships", []):
            events.append({
                "id": f"EVT_{uuid.uuid4().hex[:8]}",
                "timestamp": timestamp,
                "type": "schema",
                "subType": "relationship_added",
                "status": "detected",
                "title": f"New Relationship: {rel}",
                "description": f"New relationship type '{rel}' detected",
                "changes": [{"type": "relationship", "relType": rel, "action": "added"}],
                "version": version,
            })

        # Property change events
        for pc in diff.get("propertyChanges", []):
            if pc.get("addedProperties"):
                events.append({
                    "id": f"EVT_{uuid.uuid4().hex[:8]}",
                    "timestamp": timestamp,
                    "type": "schema",
                    "subType": "properties_added",
                    "status": "detected",
                    "title": f"New Properties on {pc['label']}",
                    "description": f"Added properties: {', '.join(pc['addedProperties'])}",
                    "changes": [
                        {"type": "property", "label": pc["label"], "property": p, "action": "added"}
                        for p in pc["addedProperties"]
                    ],
                    "version": version,
                })

        if events:
            logger.info("Generated %d change events for version %s", len(events), version)
        else:
            logger.debug("No change events generated for version %s", version)

        return events
