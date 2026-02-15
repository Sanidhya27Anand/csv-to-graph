"""
TTL Resolver.
Resolves user query terms to Neo4j labels using the TTL ontology synonyms.
Uses n10s Resource nodes with synonyms and ns0__mapsToNeo4j properties.
Supports: multi-word terms, plural/singular normalization, case-insensitive matching.
"""

import logging
from typing import Any, Dict, List

from backend.core.n10s_manager import N10sManager

logger = logging.getLogger(__name__)


class TTLResolver:
    """Resolves natural language terms to Neo4j labels via TTL synonyms."""

    def __init__(self, n10s_manager: N10sManager = None):
        self.n10s = n10s_manager or N10sManager()
        self.synonym_map = self._load_synonyms()
        logger.info("TTL Resolver loaded %d synonyms", len(self.synonym_map))

    def reload(self):
        """Reload synonyms from n10s. Call after ontology updates."""
        self.synonym_map = self._load_synonyms()
        logger.info("TTL Resolver reloaded: %d synonyms", len(self.synonym_map))

    def _load_synonyms(self) -> Dict[str, Dict[str, str]]:
        """Load synonym → Neo4j label mappings from n10s."""
        return self.n10s.get_synonyms()

    def _normalize_token(self, token: str):
        """Try to match a token, handling plurals."""
        clean = token.strip(".,!?;:")
        if clean in self.synonym_map:
            return clean
        # Try removing 's' (plural)
        if clean.endswith("s") and len(clean) > 1:
            singular = clean[:-1]
            if singular in self.synonym_map:
                return singular
        # Try removing 'es' (plural)
        if clean.endswith("es") and len(clean) > 2:
            singular = clean[:-2]
            if singular in self.synonym_map:
                return singular
        return None

    def resolve_query(self, user_query: str) -> List[Dict[str, str]]:
        """
        Resolve all synonym matches in a user query.

        Args:
            user_query: Natural language query string.

        Returns:
            List of resolved mappings: [{user_term, maps_to, type}]
        """
        query_lower = user_query.lower()
        resolved = []

        # Phase 1: Multi-word term matching
        for term, mapping in self.synonym_map.items():
            if " " in term and term in query_lower:
                resolved.append({
                    "user_term": term,
                    "maps_to": mapping["neo4j_label"],
                    "type": mapping["type"],
                })

        # Phase 2: Single-token matching with normalization
        tokens = query_lower.split()
        resolved_terms = {r["user_term"] for r in resolved}

        for token in tokens:
            normalized = self._normalize_token(token)
            if normalized and normalized not in resolved_terms:
                mapping = self.synonym_map[normalized]
                resolved.append({
                    "user_term": token.strip(".,!?;:"),
                    "maps_to": mapping["neo4j_label"],
                    "type": mapping["type"],
                })
                resolved_terms.add(normalized)

        return resolved

    def format_for_llm(self, resolved: List[Dict[str, str]]) -> str:
        """Format resolved synonyms as context for the LLM prompt."""
        if not resolved:
            return ""
        context = "\nRESOLVED SYNONYMS (use these Neo4j labels):\n"
        for item in resolved:
            context += f"- '{item['user_term']}' → {item['maps_to']} ({item['type']})\n"
        return context

    def resolve_and_format(self, user_query: str) -> str:
        """Convenience: resolve + format in one call."""
        resolved = self.resolve_query(user_query)
        return self.format_for_llm(resolved)
