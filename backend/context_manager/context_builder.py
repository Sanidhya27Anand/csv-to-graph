"""
Context Builder (Phase 4).
Builds the dynamic LLM context from Neo4j schema + n10s ontology + sample data.
This context is injected into LLM prompts for query generation.
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager
from backend.schema_manager.schema_detector import SchemaDetector

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

INTERNAL_PREFIXES = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_NsPrefDef", "Resource", "_GraphConfig", "RULE")


class ContextBuilder:
    """Builds dynamic LLM context from live data sources."""

    def __init__(self):
        self.neo4j = Neo4jClient()
        self.n10s = N10sManager()
        self.detector = SchemaDetector()

    def build(self) -> Dict[str, Any]:
        """
        Build a complete LLM context from current database state.

        Returns:
            Context dict with schema, ontology, samples, constraints, metadata.
        """
        start = time.time()

        # Schema
        schema = self._build_schema_context()

        # Ontology
        ontology = self._build_ontology_context()

        # Sample data
        samples = self._build_sample_context(schema.get("labels", []))

        # Cypher constraints
        constraints = config.CYPHER_FORBIDDEN_FUNCTIONS + [
            "DO NOT USE dateTrunc()",
            "DO NOT USE date().week or date().month",
            "ONLY use date() function for date extraction",
            "ONLY generate read-only queries (MATCH, RETURN, WITH, WHERE, ORDER BY)",
        ]

        # Estimate tokens
        schema_tokens = len(json.dumps(schema)) // 4
        ontology_tokens = len(json.dumps(ontology)) // 4
        sample_tokens = len(json.dumps(samples)) // 4
        constraint_tokens = 300
        total_tokens = schema_tokens + ontology_tokens + sample_tokens + constraint_tokens

        build_time = round(time.time() - start, 3)

        context = {
            "schemaVersion": datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S"),
            "lastUpdated": datetime.now(timezone.utc).isoformat(),
            "schema": schema,
            "ontology": ontology,
            "sampleData": samples,
            "cypherConstraints": constraints,
            "tokenEstimate": {
                "schema": schema_tokens,
                "ontology": ontology_tokens,
                "samples": sample_tokens,
                "constraints": constraint_tokens,
                "total": total_tokens,
                "maxAllowed": 20000,
                "percentage": round(total_tokens / 20000 * 100, 1),
            },
            "metadata": {
                "buildTime": build_time,
                "model": config.MODEL_1_NAME,
                "neo4jVersion": "5.26",
            },
        }

        logger.info(
            "Context built in %.3fs: %d tokens (%d%% of max)",
            build_time, total_tokens, context["tokenEstimate"]["percentage"],
        )

        return context

    def _build_schema_context(self) -> Dict[str, Any]:
        """Extract schema info from Neo4j."""
        labels = [
            l for l in self.neo4j.get_node_labels()
            if not any(l.startswith(p) for p in INTERNAL_PREFIXES)
        ]

        nodes = {}
        for label in labels:
            props = self.neo4j.get_node_properties(label)
            count = self.neo4j.get_node_count(label)
            nodes[label] = {
                "properties": props,
                "count": count,
            }

        rel_types = self.neo4j.get_relationship_types()
        relationships = []
        for rt in rel_types:
            try:
                info = self.neo4j.run_query_single(
                    f"MATCH (a)-[r:`{rt}`]->(b) "
                    f"RETURN labels(a)[0] AS from, labels(b)[0] AS to, count(r) AS count"
                )
                if info:
                    relationships.append({
                        "type": rt,
                        "from": info["from"],
                        "to": info["to"],
                        "count": info["count"],
                    })
            except Exception:
                pass

        return {
            "labels": labels,
            "nodes": nodes,
            "relationships": relationships,
        }

    def _build_ontology_context(self) -> Dict[str, Any]:
        """Extract ontology info from n10s."""
        summary = self.n10s.get_ontology_summary()

        # Build synonym map
        synonym_map = {}
        for label, syns in summary.get("synonyms", {}).items():
            syn_list = syns if isinstance(syns, list) else [syns]
            synonym_map[label] = syn_list

        return {
            "classCount": summary.get("classCount", 0),
            "propertyCount": summary.get("totalProperties", 0),
            "synonyms": synonym_map,
            "classes": [
                {"label": c.get("label", ""), "uri": c.get("uri", "")}
                for c in summary.get("classes", [])
            ],
        }

    def _build_sample_context(self, labels: List[str], limit: int = 3) -> Dict[str, Any]:
        """Get sample data for each label."""
        samples = {}
        for label in labels:
            try:
                rows = self.neo4j.run_query(f"MATCH (n:`{label}`) RETURN n LIMIT {limit}")
                samples[label] = [dict(r.get("n", {})) for r in rows]
            except Exception:
                samples[label] = []
        return samples
