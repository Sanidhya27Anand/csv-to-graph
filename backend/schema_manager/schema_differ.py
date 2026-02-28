"""
Schema Differ (Phase 2).
Compares two schema snapshots and produces a structured diff.
"""

import logging
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


class SchemaDiffer:
    """Compares schema snapshots to detect changes."""

    def diff(self, old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
        """
        Compare two schema snapshots.

        Args:
            old: Previous schema snapshot.
            new: Current schema snapshot.

        Returns:
            Diff dict with added/removed/modified labels, relationships, properties.
        """
        old_labels = set(old.get("labels", []))
        new_labels = set(new.get("labels", []))

        added_labels = sorted(new_labels - old_labels)
        removed_labels = sorted(old_labels - new_labels)

        # Relationship diffs
        old_rels = {r["type"] for r in old.get("relationships", [])}
        new_rels = {r["type"] for r in new.get("relationships", [])}
        added_rels = sorted(new_rels - old_rels)
        removed_rels = sorted(old_rels - new_rels)

        # Property diffs per label
        property_changes = []
        old_details = old.get("nodeDetails", {})
        new_details = new.get("nodeDetails", {})

        for label in new_labels & old_labels:
            old_props = set(old_details.get(label, {}).get("properties", []))
            new_props = set(new_details.get(label, {}).get("properties", []))

            added_props = sorted(new_props - old_props)
            removed_props = sorted(old_props - new_props)

            if added_props or removed_props:
                property_changes.append({
                    "label": label,
                    "addedProperties": added_props,
                    "removedProperties": removed_props,
                })

        # Count changes
        old_count = old_details.get(label, {}).get("count", 0) if old_details else 0
        new_count = new_details.get(label, {}).get("count", 0) if new_details else 0

        has_changes = bool(added_labels or removed_labels or added_rels or removed_rels or property_changes)

        diff_result = {
            "hasChanges": has_changes,
            "addedLabels": added_labels,
            "removedLabels": removed_labels,
            "addedRelationships": added_rels,
            "removedRelationships": removed_rels,
            "propertyChanges": property_changes,
            "summary": self._build_summary(
                added_labels, removed_labels, added_rels, removed_rels, property_changes
            ),
        }

        if has_changes:
            logger.info(
                "Schema diff: +%d/-%d labels, +%d/-%d rels, %d property changes",
                len(added_labels), len(removed_labels),
                len(added_rels), len(removed_rels),
                len(property_changes),
            )
        else:
            logger.debug("Schema diff: no changes detected")

        return diff_result

    def _build_summary(
        self,
        added_labels, removed_labels, added_rels, removed_rels, property_changes,
    ) -> str:
        """Build a human-readable summary of changes."""
        parts = []
        if added_labels:
            parts.append(f"New labels: {', '.join(added_labels)}")
        if removed_labels:
            parts.append(f"Removed labels: {', '.join(removed_labels)}")
        if added_rels:
            parts.append(f"New relationships: {', '.join(added_rels)}")
        if removed_rels:
            parts.append(f"Removed relationships: {', '.join(removed_rels)}")
        if property_changes:
            for pc in property_changes:
                if pc["addedProperties"]:
                    parts.append(f"{pc['label']}: +properties {pc['addedProperties']}")
                if pc["removedProperties"]:
                    parts.append(f"{pc['label']}: -properties {pc['removedProperties']}")
        return "; ".join(parts) if parts else "No changes"
