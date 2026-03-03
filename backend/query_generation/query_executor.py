"""
Query Executor.
Executes validated read-only Cypher queries against Neo4j.
Double-checks validation before execution as a safety net.
"""

import logging
import time
from typing import Any, Dict, List

from backend.core.neo4j_client import Neo4jClient
from backend.query_generation.query_validator import QueryValidator

logger = logging.getLogger(__name__)


class QueryExecutor:
    """Executes validated read-only queries."""

    def __init__(self, neo4j_client: Neo4jClient = None):
        self.neo4j = neo4j_client or Neo4jClient()
        self.validator = QueryValidator()

    def execute(self, cypher: str) -> Dict[str, Any]:
        """
        Validate and execute a Cypher query.

        Args:
            cypher: The Cypher query to execute.

        Returns:
            Dict with data, row_count, latency, and validation info.
        """
        # Double-check validation
        is_valid, issues = self.validator.validate(cypher)
        if not is_valid:
            return {
                "success": False,
                "valid": False,
                "issues": issues,
                "data": [],
                "row_count": 0,
                "error": f"Validation failed: {'; '.join(issues)}",
            }

        start = time.time()

        try:
            records = self.neo4j.run_query(cypher)
            latency_ms = int((time.time() - start) * 1000)

            # Convert Neo4j records to plain dicts
            data = []
            for record in records:
                row = {}
                for key, value in record.items():
                    row[key] = self._serialize_value(value)
                data.append(row)

            return {
                "success": True,
                "valid": True,
                "data": data,
                "row_count": len(data),
                "latency_ms": latency_ms,
            }

        except Exception as e:
            latency_ms = int((time.time() - start) * 1000)
            logger.error("Query execution failed: %s → %s", cypher[:100], e)
            return {
                "success": False,
                "valid": True,
                "data": [],
                "row_count": 0,
                "latency_ms": latency_ms,
                "error": str(e),
            }

    @staticmethod
    def _serialize_value(value: Any) -> Any:
        """Convert Neo4j types to JSON-serializable Python types."""
        if value is None:
            return None
        if isinstance(value, (int, float, str, bool)):
            return value
        if isinstance(value, list):
            return [QueryExecutor._serialize_value(v) for v in value]
        if isinstance(value, dict):
            return {k: QueryExecutor._serialize_value(v) for k, v in value.items()}
        # Neo4j Node, Relationship, etc.
        if hasattr(value, "items"):
            return dict(value.items())
        return str(value)
