"""
TTL Validator (Phase 3).
Validates generated TTL using rdflib for syntax correctness.
"""

import logging
from typing import Any, Dict, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class TTLValidator:
    """Validates TTL syntax using rdflib."""

    # Standard prefixes to prepend if missing
    STANDARD_PREFIXES = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix hcb:  <http://example.org/healthcare-billing#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
"""

    def validate(self, ttl_content: str) -> Tuple[bool, str]:
        """
        Validate TTL content for syntax correctness.

        Args:
            ttl_content: TTL string to validate.

        Returns:
            Tuple of (is_valid, error_message_or_empty_string).
        """
        try:
            from rdflib import Graph

            g = Graph()

            # Prepend standard prefixes if not present
            full_ttl = ttl_content
            if "@prefix" not in ttl_content and "PREFIX" not in ttl_content:
                full_ttl = self.STANDARD_PREFIXES + "\n" + ttl_content

            g.parse(data=full_ttl, format="turtle")

            triple_count = len(g)
            logger.info("TTL validation passed: %d triples", triple_count)
            return True, ""

        except Exception as e:
            error_msg = str(e)
            logger.warning("TTL validation failed: %s", error_msg)
            return False, error_msg

    def validate_and_count(self, ttl_content: str) -> Dict[str, Any]:
        """
        Validate and return detailed stats.

        Returns:
            Dict with is_valid, triple_count, classes, properties.
        """
        try:
            from rdflib import Graph, RDF, OWL, RDFS

            g = Graph()
            full_ttl = ttl_content
            if "@prefix" not in ttl_content and "PREFIX" not in ttl_content:
                full_ttl = self.STANDARD_PREFIXES + "\n" + ttl_content

            g.parse(data=full_ttl, format="turtle")

            classes = list(g.subjects(RDF.type, OWL.Class))
            datatype_props = list(g.subjects(RDF.type, OWL.DatatypeProperty))
            object_props = list(g.subjects(RDF.type, OWL.ObjectProperty))

            return {
                "isValid": True,
                "tripleCount": len(g),
                "classCount": len(classes),
                "datatypePropertyCount": len(datatype_props),
                "objectPropertyCount": len(object_props),
                "error": None,
            }
        except Exception as e:
            return {
                "isValid": False,
                "tripleCount": 0,
                "classCount": 0,
                "datatypePropertyCount": 0,
                "objectPropertyCount": 0,
                "error": str(e),
            }
