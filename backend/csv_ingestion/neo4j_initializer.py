"""
Neo4j Initializer.
Executes validated and human-approved Cypher statements.
Phase 1: CRUD operations are allowed for initial database setup.
Logs all operations for audit trail.
"""

import csv
import io
import logging
from typing import Any, Dict, List

from backend.core.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)


class Neo4jInitializer:
    """Executes approved Cypher to create schema and import data."""

    def __init__(self, neo4j_client: Neo4jClient = None) -> None:
        self.neo4j = neo4j_client or Neo4jClient()

    def execute_statements(
        self,
        statements: List[str],
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute a list of Cypher statements sequentially.

        Args:
            statements: List of validated Cypher statements.
            dry_run: If True, log statements without executing.

        Returns:
            Execution report with per-statement results.
        """
        results = []
        success_count = 0
        error_count = 0

        for i, stmt in enumerate(statements):
            if not stmt.strip():
                continue

            if dry_run:
                logger.info("[DRY RUN] Statement #%d: %s", i + 1, stmt[:120])
                results.append({
                    "index": i,
                    "statement": stmt[:200],
                    "status": "skipped",
                    "message": "Dry run - not executed",
                })
                continue

            try:
                logger.info("Executing statement #%d: %s", i + 1, stmt[:120])
                result = self.neo4j.run_write(stmt)
                results.append({
                    "index": i,
                    "statement": stmt[:200],
                    "status": "success",
                    "recordCount": len(result),
                })
                success_count += 1
            except Exception as e:
                logger.error("Statement #%d failed: %s → %s", i + 1, stmt[:80], e)
                results.append({
                    "index": i,
                    "statement": stmt[:200],
                    "status": "error",
                    "error": str(e),
                })
                error_count += 1

        report = {
            "totalStatements": len(statements),
            "successCount": success_count,
            "errorCount": error_count,
            "dryRun": dry_run,
            "results": results,
        }

        logger.info(
            "Execution complete: %d success, %d errors (dry_run=%s)",
            success_count, error_count, dry_run,
        )

        return report

    def import_csv_data(
        self,
        csv_content: str,
        node_label: str,
        property_mapping: Dict[str, str] = None,
        id_column: str = None,
    ) -> Dict[str, Any]:
        """
        Import CSV data as nodes into Neo4j using UNWIND.

        Args:
            csv_content: Raw CSV text.
            node_label: The Neo4j node label.
            property_mapping: Optional column→property name mapping.
                              If None, uses column names as-is.
            id_column: Column to use as the merge key (for upsert).

        Returns:
            Import result with count.
        """
        reader = csv.DictReader(io.StringIO(csv_content))
        rows = list(reader)

        if not rows:
            return {"success": False, "error": "CSV has no data rows", "count": 0}

        # Build the property string
        columns = rows[0].keys()
        mapping = property_mapping or {col: col for col in columns}

        props = ", ".join(f"{mapping.get(col, col)}: row.{col}" for col in columns)

        if id_column and id_column in columns:
            # Use MERGE for upsert
            merge_prop = mapping.get(id_column, id_column)
            cypher = (
                f"UNWIND $rows AS row "
                f"MERGE (n:`{node_label}` {{{merge_prop}: row.{id_column}}}) "
                f"SET n += {{{props}}}"
            )
        else:
            # Use CREATE
            cypher = (
                f"UNWIND $rows AS row "
                f"CREATE (n:`{node_label}` {{{props}}})"
            )

        try:
            logger.info("Importing %d rows as :%s nodes", len(rows), node_label)
            self.neo4j.run_write(cypher, {"rows": rows})
            count = self.neo4j.get_node_count(node_label)
            return {
                "success": True,
                "nodeLabel": node_label,
                "rowsProcessed": len(rows),
                "totalNodes": count,
                "cypher": cypher,
            }
        except Exception as e:
            logger.error("CSV import failed for %s: %s", node_label, e)
            return {
                "success": False,
                "error": str(e),
                "nodeLabel": node_label,
                "rowsProcessed": 0,
            }

    def execute_single(self, statement: str) -> Dict[str, Any]:
        """Execute a single Cypher statement."""
        try:
            result = self.neo4j.run_write(statement)
            return {
                "success": True,
                "statement": statement[:200],
                "recordCount": len(result),
            }
        except Exception as e:
            return {
                "success": False,
                "statement": statement[:200],
                "error": str(e),
            }
