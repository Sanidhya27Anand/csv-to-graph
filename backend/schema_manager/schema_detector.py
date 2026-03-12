"""
Schema Detector (Phase 2).
Polls Neo4j metadata to capture the current schema state.
Returns a snapshot dict that can be compared against previous versions.
"""

import logging
from typing import Any, Dict, List

from backend.core.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

# n10s internal labels to skip
INTERNAL_PREFIXES = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_NsPrefDef", "Resource", "_GraphConfig")


class SchemaDetector:
    """Detects and captures the current Neo4j schema."""

    def __init__(self, neo4j_client: Neo4jClient = None):
        self.neo4j = neo4j_client or Neo4jClient()

    def detect(self) -> Dict[str, Any]:
        """
        Capture a full snapshot of the current Neo4j schema.

        Returns:
            Schema snapshot dict with labels, properties, relationships, constraints.
        """
        labels = self._get_filtered_labels()
        relationships = self._get_relationships()
        node_details = {}

        for label in labels:
            props = self.neo4j.get_node_properties(label)
            count = self.neo4j.get_node_count(label)
            node_details[label] = {
                "properties": sorted(props),
                "count": count,
            }

        constraints = self._get_constraints()
        indexes = self._get_indexes()

        snapshot = {
            "labels": sorted(labels),
            "relationships": relationships,
            "nodeDetails": node_details,
            "constraints": constraints,
            "indexes": indexes,
            "totalNodes": sum(d["count"] for d in node_details.values()),
            "totalLabels": len(labels),
            "totalRelationshipTypes": len(relationships),
        }

        logger.info(
            "Schema detected: %d labels, %d rel types, %d total nodes",
            snapshot["totalLabels"],
            snapshot["totalRelationshipTypes"],
            snapshot["totalNodes"],
        )

        return snapshot

    def _get_filtered_labels(self) -> List[str]:
        """Get node labels excluding n10s internals."""
        all_labels = self.neo4j.get_node_labels()
        return [
            l for l in all_labels
            if not any(l.startswith(p) for p in INTERNAL_PREFIXES)
            and l != "RULE"  # Skip auditor RULE nodes
        ]

    def _get_relationships(self) -> List[Dict[str, Any]]:
        """Get relationship types with from/to label info."""
        rel_types = self.neo4j.get_relationship_types()
        relationships = []

        for rel_type in rel_types:
            try:
                info = self.neo4j.run_query_single(
                    f"MATCH (a)-[r:`{rel_type}`]->(b) "
                    f"RETURN labels(a)[0] AS fromLabel, labels(b)[0] AS toLabel, "
                    f"count(r) AS count LIMIT 1"
                )
                if info:
                    relationships.append({
                        "type": rel_type,
                        "fromLabel": info["fromLabel"],
                        "toLabel": info["toLabel"],
                        "count": info["count"],
                    })
            except Exception as e:
                logger.warning("Failed to get info for rel %s: %s", rel_type, e)

        return relationships

    def _get_constraints(self) -> List[Dict[str, str]]:
        """Get constraints in simplified form."""
        try:
            raw = self.neo4j.get_constraints()
            return [
                {
                    "name": c.get("name", ""),
                    "type": c.get("type", ""),
                    "entityType": c.get("entityType", ""),
                    "labelsOrTypes": str(c.get("labelsOrTypes", [])),
                    "properties": str(c.get("properties", [])),
                }
                for c in raw
            ]
        except Exception:
            return []

    def _get_indexes(self) -> List[Dict[str, str]]:
        """Get indexes in simplified form."""
        try:
            raw = self.neo4j.get_indexes()
            return [
                {
                    "name": i.get("name", ""),
                    "type": i.get("type", ""),
                    "labelsOrTypes": str(i.get("labelsOrTypes", [])),
                    "properties": str(i.get("properties", [])),
                }
                for i in raw
            ]
        except Exception:
            return []
