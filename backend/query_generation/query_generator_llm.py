"""
Query Generator (LLM).
Converts natural language questions to Cypher queries using DeepSeek-V3.
Uses the TTL Resolver for synonym resolution BEFORE sending to LLM.
Phase 5: STRICT READ-ONLY.
"""

import logging
import re
import time
from typing import Any, Dict

from backend.core.llm_client import LLMClient
from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager
from backend.core.ttl_resolver import TTLResolver

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a Neo4j Cypher query expert for a healthcare billing database.
You generate ONLY read-only Cypher queries. NEVER use CREATE, DELETE, SET, MERGE, or REMOVE.

SCHEMA:
{schema_text}

{synonym_context}

CRITICAL CONSTRAINTS FOR Neo4j 5.26:
- DO NOT USE dateTrunc() — not supported
- DO NOT USE date().week or date().month — not available  
- ALWAYS use WITH clauses before aggregations
- Date properties: use date(c.fromdatetime) format
- Variable names must be properly scoped
- ONLY generate MATCH/RETURN/WITH/WHERE/ORDER BY/LIMIT queries
- NEVER generate CREATE, DELETE, SET, MERGE, REMOVE, DROP

OUTPUT: Return ONLY the Cypher query. No explanations, no markdown fences, no comments."""

USER_PROMPT_TEMPLATE = """Generate a Cypher query for this question:

{question}

Return ONLY the Cypher query."""


class QueryGeneratorLLM:
    """Generates read-only Cypher from natural language using LLM + TTL resolver."""

    def __init__(self, llm_client: LLMClient = None):
        self.llm = llm_client or LLMClient()
        self.neo4j = Neo4jClient()
        self.resolver = TTLResolver()

    def generate(self, question: str) -> Dict[str, Any]:
        """
        Generate a Cypher query from a natural language question.
        Pipeline: Resolve synonyms → Build schema context → LLM generates Cypher.
        """
        start = time.time()

        # Step 1: Resolve synonyms via TTL
        resolved = self.resolver.resolve_query(question)
        synonym_context = self.resolver.format_for_llm(resolved)

        # Step 2: Build schema context
        schema_text = self._build_schema_text()

        system = SYSTEM_PROMPT.format(
            schema_text=schema_text,
            synonym_context=synonym_context or "No synonyms resolved.",
        )
        user = USER_PROMPT_TEMPLATE.format(question=question)

        # Step 3: Call LLM
        cypher = self.llm.generate_cypher(
            system_prompt=system,
            user_prompt=user,
        )

        cypher = self._clean_cypher(cypher)

        latency_ms = int((time.time() - start) * 1000)

        return {
            "cypher": cypher,
            "model_name": "DeepSeek-V3",
            "latency_ms": latency_ms,
            "resolved_synonyms": resolved,
            "context_used": {
                "schema_length": len(schema_text),
                "synonym_count": len(resolved),
            },
        }

    def _build_schema_text(self) -> str:
        """Build schema description from live Neo4j."""
        try:
            labels = self.neo4j.get_node_labels()
            skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_", "Resource", "RULE")
            labels = [l for l in labels if not any(l.startswith(p) for p in skip)]

            lines = []
            for label in labels:
                props = self.neo4j.get_node_properties(label)
                count = self.neo4j.get_node_count(label)
                lines.append(f"(:{label}) — {count} nodes, properties: {props}")

            rels = self.neo4j.get_relationship_types()
            for rel in rels:
                try:
                    info = self.neo4j.run_query_single(
                        f"MATCH (a)-[r:`{rel}`]->(b) "
                        f"RETURN labels(a)[0] AS from_l, labels(b)[0] AS to_l, count(r) AS cnt"
                    )
                    if info:
                        lines.append(f"(:{info['from_l']})-[:{rel}]->(:{info['to_l']}) — {info['cnt']} relationships")
                except Exception:
                    pass

            return "\n".join(lines) if lines else "Schema unavailable"
        except Exception as e:
            logger.error("Failed to build schema text: %s", e)
            return "Schema unavailable"

    @staticmethod
    def _clean_cypher(raw: str) -> str:
        """Remove markdown fences and clean whitespace."""
        cleaned = re.sub(r"```(?:cypher|sql)?\s*\n?", "", raw)
        cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE)
        return cleaned.strip()
