"""
Neosemantics (n10s) Manager.
Handles all interactions with the n10s plugin for ontology management in Neo4j.
Supports loading/querying TTL ontologies and managing RDF data.

IMPORTANT: n10s with handleVocabUris=SHORTEN stores data as:
  - :Resource nodes with properties like ns0__mapsToNeo4j, synonyms
  - :owl__Class, :owl__DatatypeProperty, :owl__ObjectProperty labels
  The actual property names depend on the n10s config.
"""

import logging
from typing import Any, Dict, List, Optional

from backend.core.neo4j_client import Neo4jClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class N10sManager:
    """Manages Neosemantics (n10s) operations for ontology handling."""

    def __init__(self, neo4j_client: Optional[Neo4jClient] = None) -> None:
        self.neo4j = neo4j_client or Neo4jClient()

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def check_config(self) -> Dict[str, Any]:
        """Check if n10s is configured in the database."""
        try:
            result = self.neo4j.run_query_single("CALL n10s.graphconfig.show()")
            if result:
                logger.info("n10s config found: %s", result)
                return {"configured": True, "config": result}
            return {"configured": False}
        except Exception as e:
            logger.warning("n10s config check failed: %s", e)
            return {"configured": False, "error": str(e)}

    def init_config(
        self,
        handle_vocab_uris: str = "SHORTEN",
        handle_rdf_types: str = "LABELS",
    ) -> Dict[str, Any]:
        """Initialize n10s graph config. Only needed once per database."""
        try:
            self.neo4j.run_write(
                "CALL n10s.graphconfig.init("
                "{handleVocabUris: $handleVocabUris, handleRDFTypes: $handleRDFTypes})",
                {
                    "handleVocabUris": handle_vocab_uris,
                    "handleRDFTypes": handle_rdf_types,
                },
            )
            logger.info("n10s config initialized (vocabUris=%s, rdfTypes=%s)",
                        handle_vocab_uris, handle_rdf_types)
            return {"success": True}
        except Exception as e:
            logger.error("Failed to init n10s config: %s", e)
            return {"success": False, "error": str(e)}

    # ------------------------------------------------------------------
    # Ontology import
    # ------------------------------------------------------------------

    def import_ttl_inline(self, ttl_content: str) -> Dict[str, Any]:
        """Import TTL content directly into Neo4j via n10s."""
        try:
            result = self.neo4j.run_query_single(
                "CALL n10s.rdf.import.inline($ttl, 'Turtle')",
                {"ttl": ttl_content},
            )
            logger.info("TTL imported via n10s: %s", result)
            return {"success": True, "result": result}
        except Exception as e:
            err_str = str(e)
            logger.error("TTL n10s import failed: %s", err_str)

            # Common fix: if n10s isn't configured, try to init it
            if "graphconfig" in err_str.lower() or "not found" in err_str.lower():
                try:
                    self.init_config()
                    self.add_namespace_prefix()
                    result = self.neo4j.run_query_single(
                        "CALL n10s.rdf.import.inline($ttl, 'Turtle')",
                        {"ttl": ttl_content},
                    )
                    logger.info("TTL imported after re-init: %s", result)
                    return {"success": True, "result": result}
                except Exception as e2:
                    logger.error("TTL import retry also failed: %s", e2)

            return {"success": False, "error": err_str}

    def import_ttl_file(self, file_path: str) -> Dict[str, Any]:
        """Import a TTL file into Neo4j via n10s (using file:// URI)."""
        file_uri = f"file:///{file_path.lstrip('/')}"
        try:
            result = self.neo4j.run_query_single(
                "CALL n10s.rdf.import.fetch($uri, 'Turtle')",
                {"uri": file_uri},
            )
            logger.info("TTL file imported from %s: %s", file_path, result)
            return {"success": True, "result": result}
        except Exception as e:
            logger.error("TTL file import failed: %s", e)
            return {"success": False, "error": str(e)}

    def delete_ontology(self) -> Dict[str, Any]:
        """Delete all n10s-imported RDF data."""
        try:
            self.neo4j.run_write(
                "MATCH (n) WHERE any(label IN labels(n) WHERE label STARTS WITH 'owl__') DETACH DELETE n"
            )
            self.neo4j.run_write(
                "MATCH (n) WHERE any(label IN labels(n) WHERE label STARTS WITH 'skos__') DETACH DELETE n"
            )
            self.neo4j.run_write(
                "MATCH (n) WHERE any(label IN labels(n) WHERE label STARTS WITH 'rdfs__') DETACH DELETE n"
            )
            logger.info("Ontology data deleted from Neo4j")
            return {"success": True}
        except Exception as e:
            logger.error("Failed to delete ontology: %s", e)
            return {"success": False, "error": str(e)}

    # ------------------------------------------------------------------
    # Ontology querying — works with ACTUAL n10s data structure
    # ------------------------------------------------------------------

    def get_owl_classes(self) -> List[Dict[str, Any]]:
        """
        Return all OWL classes. Tries multiple query patterns since n10s
        storage varies by config (SHORTEN vs KEEP etc.).
        """
        # Primary: Resource nodes with ns0__mapsToNeo4j (how n10s SHORTEN stores it)
        results = self.neo4j.run_query("""
            MATCH (n:Resource)
            WHERE n.ns0__mapsToNeo4j IS NOT NULL
            RETURN 
                n.uri AS uri,
                n.rdfs__label AS label,
                n.rdfs__comment AS comment,
                n.ns0__mapsToNeo4j AS neo4jLabel,
                n.synonyms AS synonyms
            ORDER BY n.rdfs__label
        """)

        if results:
            return results

        # Fallback: owl__Class label pattern
        results = self.neo4j.run_query("""
            MATCH (c:owl__Class)
            RETURN 
                c.uri AS uri,
                c.rdfs__label AS label,
                c.rdfs__comment AS comment,
                c.ns0__mapsToNeo4j AS neo4jLabel,
                c.`skos__altLabel` AS synonyms
            ORDER BY c.rdfs__label
        """)

        return results

    def get_owl_properties(self) -> List[Dict[str, Any]]:
        """Return all OWL properties (datatype + object)."""
        # Datatype properties
        datatype = self.neo4j.run_query("""
            MATCH (p:owl__DatatypeProperty)
            RETURN p.uri AS uri, p.rdfs__label AS label, 'datatype' AS type,
                   p.ns0__mapsToNeo4j AS neo4jLabel
            ORDER BY p.rdfs__label
        """)

        # Object properties
        object_props = self.neo4j.run_query("""
            MATCH (p:owl__ObjectProperty)
            RETURN p.uri AS uri, p.rdfs__label AS label, 'object' AS type,
                   p.ns0__mapsToNeo4j AS neo4jLabel
            ORDER BY p.rdfs__label
        """)

        return datatype + object_props

    def get_synonyms(self) -> Dict[str, Dict[str, str]]:
        """
        Load synonym → Neo4j label mappings.
        Primary: n10s Resource nodes. Fallback: TTL file parsing.
        Returns: {synonym_lowercase: {neo4j_label, type}}
        """
        synonym_map = {}

        # Try n10s first
        try:
            results = self.neo4j.run_query("""
                MATCH (n:Resource)
                WHERE n.synonyms IS NOT NULL AND n.ns0__mapsToNeo4j IS NOT NULL
                RETURN n.synonyms AS synonyms, n.ns0__mapsToNeo4j AS neo4jLabel
            """)

            for record in results:
                synonyms = record.get("synonyms", [])
                neo4j_label = record.get("neo4jLabel", "")

                if isinstance(synonyms, str):
                    synonyms = [s.strip() for s in synonyms.split(",")]
                elif not isinstance(synonyms, list):
                    synonyms = [str(synonyms)]

                for syn in synonyms:
                    if syn:
                        synonym_map[syn.lower()] = {
                            "neo4j_label": neo4j_label,
                            "type": "node_label",
                        }
        except Exception as e:
            logger.warning("n10s synonym query failed: %s", e)

        # ALWAYS also parse TTL file (source of truth)
        _, ttl_synonyms = self._parse_ttl_file()
        for neo4j_label, syns in ttl_synonyms.items():
            for syn in syns:
                key = syn.lower()
                if key not in synonym_map:
                    synonym_map[key] = {
                        "neo4j_label": neo4j_label,
                        "type": "node_label",
                    }

        return synonym_map

    def get_ontology_summary(self) -> Dict[str, Any]:
        """
        Return ontology summary. Tries n10s first, then falls back to
        parsing the TTL file directly. Merges both sources.
        """
        classes = self.get_owl_classes()
        properties = self.get_owl_properties()

        # Collect synonyms from n10s — grouped by neo4j label
        synonyms: Dict[str, List[str]] = {}
        for c in classes:
            label = c.get("neo4jLabel") or c.get("label") or ""
            syns = c.get("synonyms")
            if syns:
                if isinstance(syns, str):
                    syns = [s.strip() for s in syns.split(",")]
                elif isinstance(syns, list):
                    pass
                else:
                    syns = [str(syns)]
                if label and syns:
                    synonyms[label] = syns

        # FALLBACK: If n10s returned few/no classes, parse TTL file directly
        ttl_classes, ttl_synonyms = self._parse_ttl_file()
        if ttl_classes:
            # Merge: TTL file is source of truth, n10s supplements
            for tc in ttl_classes:
                neo4j_label = tc.get("neo4jLabel", "")
                if neo4j_label and not any(c.get("neo4jLabel") == neo4j_label for c in classes):
                    classes.append(tc)

            for label, syns in ttl_synonyms.items():
                if label not in synonyms:
                    synonyms[label] = syns
                else:
                    # Merge: add any synonyms from TTL that n10s missed
                    existing = set(synonyms[label])
                    for s in syns:
                        if s not in existing:
                            synonyms[label].append(s)

        class_count = len(classes)
        datatype_count = len([p for p in properties if p.get("type") == "datatype"])
        object_count = len([p for p in properties if p.get("type") == "object"])

        return {
            "classCount": class_count,
            "datatypePropertyCount": datatype_count,
            "objectPropertyCount": object_count,
            "totalProperties": datatype_count + object_count,
            "classes": classes,
            "properties": properties,
            "synonyms": synonyms,
        }

    def _parse_ttl_file(self):
        """
        Parse classes and synonyms directly from the TTL file.
        This is the RELIABLE fallback when n10s queries return nothing.
        """
        import re

        classes = []
        synonyms = {}

        try:
            ttl_path = config.TTL_FILE_PATH
            if not ttl_path.exists():
                return classes, synonyms

            content = ttl_path.read_text(encoding="utf-8")

            # Find all class blocks with mapsToNeo4j
            # Pattern: hcb:ClassName a owl:Class ; ... hcb:mapsToNeo4j "LABEL" ; ... skos:altLabel "x", "y" .
            # We split by "hcb:" at start of line to get blocks
            blocks = re.split(r'\n(?=hcb:\w+\s+a\s+owl:Class)', content)

            for block in blocks:
                if 'owl:Class' not in block:
                    continue

                # Extract mapsToNeo4j
                neo4j_match = re.search(r'hcb:mapsToNeo4j\s+"([^"]+)"', block)
                if not neo4j_match:
                    continue
                neo4j_label = neo4j_match.group(1)

                # Extract rdfs:label
                label_match = re.search(r'rdfs:label\s+"([^"]+)"', block)
                rdfs_label = label_match.group(1) if label_match else neo4j_label

                # Extract rdfs:comment
                comment_match = re.search(r'rdfs:comment\s+"([^"]+)"', block)
                comment = comment_match.group(1) if comment_match else ""

                # Extract URI (hcb:ClassName)
                uri_match = re.search(r'(hcb:\w+)\s+a\s+owl:Class', block)
                uri = uri_match.group(1) if uri_match else ""

                # Extract synonyms from skos:altLabel
                syn_match = re.search(r'skos:altLabel\s+(.*?)\.', block, re.DOTALL)
                syns = []
                if syn_match:
                    syn_raw = syn_match.group(1)
                    syns = re.findall(r'"([^"]+)"', syn_raw)

                classes.append({
                    "uri": uri,
                    "label": rdfs_label,
                    "comment": comment,
                    "neo4jLabel": neo4j_label,
                    "synonyms": syns,
                    "source": "ttl_file",
                })

                if syns:
                    synonyms[neo4j_label] = syns

        except Exception as e:
            logger.warning("TTL file parse failed: %s", e)

        return classes, synonyms

    # ------------------------------------------------------------------
    # Namespace management
    # ------------------------------------------------------------------

    def add_namespace_prefix(
        self,
        prefix: str = config.N10S_PREFIX,
        namespace: str = config.N10S_NAMESPACE,
    ) -> Dict[str, Any]:
        """Register a namespace prefix with n10s."""
        try:
            self.neo4j.run_write(
                "CALL n10s.nsprefixes.add($prefix, $namespace)",
                {"prefix": prefix, "namespace": namespace},
            )
            logger.info("Namespace prefix added: %s → %s", prefix, namespace)
            return {"success": True}
        except Exception as e:
            logger.error("Failed to add namespace prefix: %s", e)
            return {"success": False, "error": str(e)}

    def get_namespace_prefixes(self) -> List[Dict[str, Any]]:
        """Return all registered namespace prefixes."""
        return self.neo4j.run_query("CALL n10s.nsprefixes.list()")

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def health_check(self) -> Dict[str, Any]:
        """Check n10s plugin status."""
        config_status = self.check_config()
        ontology = self.get_ontology_summary()

        return {
            "status": "ACTIVE" if config_status.get("configured") else "NOT_CONFIGURED",
            "configured": config_status.get("configured", False),
            "classCount": ontology.get("classCount", 0),
            "propertyCount": ontology.get("totalProperties", 0),
        }
