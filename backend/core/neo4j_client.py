"""
Neo4j Connection Manager.
Provides a singleton driver instance and convenience methods for running queries.
"""

import logging
from typing import Any, Dict, List, Optional
from neo4j import GraphDatabase, Driver, Session, Result
from neo4j.exceptions import ServiceUnavailable, AuthError

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class Neo4jClient:
    """Thread-safe Neo4j connection manager."""

    _instance: Optional["Neo4jClient"] = None
    _driver: Optional[Driver] = None

    def __new__(cls) -> "Neo4jClient":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if self._driver is None:
            self._connect()

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def _connect(self) -> None:
        """Establish connection to Neo4j."""
        try:
            self._driver = GraphDatabase.driver(
                config.NEO4J_URI,
                auth=(config.NEO4J_USER, config.NEO4J_PASSWORD),
            )
            # Verify connectivity
            self._driver.verify_connectivity()
            logger.info("✅ Connected to Neo4j at %s", config.NEO4J_URI)
        except AuthError:
            logger.error("❌ Neo4j authentication failed. Check credentials.")
            raise
        except ServiceUnavailable:
            logger.error("❌ Neo4j not reachable at %s", config.NEO4J_URI)
            raise

    @property
    def driver(self) -> Driver:
        if self._driver is None:
            self._connect()
        return self._driver

    def close(self) -> None:
        """Close the driver connection."""
        if self._driver:
            self._driver.close()
            self._driver = None
            logger.info("Neo4j connection closed.")

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def run_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
        database: str = config.NEO4J_DATABASE,
    ) -> List[Dict[str, Any]]:
        """
        Execute a Cypher query and return results as a list of dicts.

        Args:
            query: Cypher query string.
            parameters: Optional query parameters.
            database: Target database name.

        Returns:
            List of record dictionaries.
        """
        parameters = parameters or {}
        with self.driver.session(database=database) as session:
            result: Result = session.run(query, parameters)
            records = [record.data() for record in result]
            logger.debug("Query returned %d records", len(records))
            return records

    def run_query_single(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
        database: str = config.NEO4J_DATABASE,
    ) -> Optional[Dict[str, Any]]:
        """Execute a query and return a single record (or None)."""
        results = self.run_query(query, parameters, database)
        return results[0] if results else None

    def run_write(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
        database: str = config.NEO4J_DATABASE,
    ) -> List[Dict[str, Any]]:
        """
        Execute a write transaction.

        Args:
            query: Cypher write query.
            parameters: Optional parameters.
            database: Target database.

        Returns:
            List of result records.
        """
        parameters = parameters or {}
        with self.driver.session(database=database) as session:
            result = session.execute_write(
                lambda tx: list(tx.run(query, parameters))
            )
            records = [record.data() for record in result]
            logger.debug("Write query returned %d records", len(records))
            return records

    # ------------------------------------------------------------------
    # Schema introspection
    # ------------------------------------------------------------------

    def get_node_labels(self) -> List[str]:
        """Return all node labels in the database."""
        records = self.run_query("CALL db.labels() YIELD label RETURN label ORDER BY label")
        return [r["label"] for r in records]

    def get_relationship_types(self) -> List[str]:
        """Return all relationship types in the database."""
        records = self.run_query("CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType ORDER BY relationshipType")
        return [r["relationshipType"] for r in records]

    def get_property_keys(self) -> List[str]:
        """Return all property keys used in the database."""
        records = self.run_query("CALL db.propertyKeys() YIELD propertyKey RETURN propertyKey ORDER BY propertyKey")
        return [r["propertyKey"] for r in records]

    def get_schema_visualization(self) -> List[Dict[str, Any]]:
        """Return schema visualization data (node types with their relationships)."""
        query = """
        CALL db.schema.visualization() YIELD nodes, relationships
        RETURN nodes, relationships
        """
        return self.run_query(query)

    def get_constraints(self) -> List[Dict[str, Any]]:
        """Return all constraints."""
        return self.run_query("SHOW CONSTRAINTS")

    def get_indexes(self) -> List[Dict[str, Any]]:
        """Return all indexes."""
        return self.run_query("SHOW INDEXES")

    def get_node_count(self, label: str) -> int:
        """Return node count for a specific label."""
        result = self.run_query_single(f"MATCH (n:`{label}`) RETURN count(n) as count")
        return result["count"] if result else 0

    def get_node_properties(self, label: str) -> List[str]:
        """Return property keys used by nodes of a given label."""
        records = self.run_query(
            f"MATCH (n:`{label}`) UNWIND keys(n) AS key RETURN DISTINCT key ORDER BY key"
        )
        return [r["key"] for r in records]

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def health_check(self) -> Dict[str, Any]:
        """Check Neo4j connectivity and return status info."""
        try:
            self.driver.verify_connectivity()
            result = self.run_query_single("CALL dbms.components() YIELD name, versions RETURN name, versions")
            return {
                "status": "ACTIVE",
                "uri": config.NEO4J_URI,
                "version": result["versions"][0] if result else "unknown",
                "name": result["name"] if result else "unknown",
            }
        except Exception as e:
            return {
                "status": "DOWN",
                "uri": config.NEO4J_URI,
                "error": str(e),
            }
