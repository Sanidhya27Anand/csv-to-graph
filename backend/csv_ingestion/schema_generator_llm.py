"""
Schema Generator (LLM).
Two-phase approach:
  1. LLM analyzes CSV + existing schema → returns a JSON DESIGN (label, properties, relationships)
  2. Python builds reliable Cypher from that design (UNWIND $rows, MATCH for relationships)

This avoids broken LOAD CSV / bad Cypher from the LLM entirely.
"""

import json
import logging
import re
from typing import Any, Dict, List

from backend.core.llm_client import LLMClient
from backend.core.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a Neo4j schema architect. Analyze the CSV structure and the existing database schema.
Return a JSON design for how to import this CSV. Do NOT write Cypher — return ONLY a JSON object.

EXISTING NEO4J SCHEMA:
{existing_schema}

Return this exact JSON structure:
{{
  "nodeLabel": "DOCTOR",
  "idColumn": "doctorid",
  "properties": [
    {{"csvColumn": "doctorid", "neo4jProp": "doctorid", "type": "integer"}},
    {{"csvColumn": "name", "neo4jProp": "name", "type": "string"}}
  ],
  "relationships": [
    {{
      "type": "WORKS_IN",
      "direction": "outgoing",
      "targetLabel": "DEPARTMENT",
      "sourceKey": "departmentid",
      "targetKey": "departmentid"
    }}
  ]
}}

RULES:
- nodeLabel: UPPERCASE, singular (DOCTOR not DOCTORS)
- idColumn: the primary key column, or null if none
- properties: map ALL CSV columns. type is one of: string, integer, float, datetime, boolean
- relationships: create relationships to EXISTING nodes where foreign keys match
  Look at the CSV column names and match them to existing node properties
  Only create relationships where the target node actually exists in the schema
- Return ONLY valid JSON. No markdown, no explanation."""

USER_PROMPT = """Design a Neo4j import schema for this CSV:

{csv_structure}

Return ONLY the JSON object."""


class SchemaGeneratorLLM:
    """Generates Neo4j schema design from CSV using LLM, then builds reliable Cypher."""

    def __init__(self, llm_client: LLMClient = None) -> None:
        self.llm = llm_client or LLMClient()
        self.neo4j = Neo4jClient()

    def generate_schema(self, csv_analysis: Dict[str, Any]) -> Dict[str, Any]:
        """
        Phase 1: LLM returns JSON design
        Phase 2: Python builds Cypher from design + actual CSV data
        """
        from backend.csv_ingestion.csv_analyzer import CSVAnalyzer
        analyzer = CSVAnalyzer()
        csv_structure = analyzer.format_for_llm(csv_analysis)

        existing_schema = self._get_existing_schema()

        system = SYSTEM_PROMPT.format(existing_schema=existing_schema)
        user = USER_PROMPT.format(csv_structure=csv_structure)

        logger.info("Asking LLM for schema design (JSON)...")
        raw_response = self.llm.generate_cypher(
            system_prompt=system,
            user_prompt=user,
        )

        # Parse JSON from LLM response
        design = self._parse_design(raw_response)
        if not design:
            # Fallback: build a basic design from the CSV analysis
            logger.warning("LLM design parse failed, using fallback")
            design = self._fallback_design(csv_analysis)

        # Phase 2: Build actual Cypher from design + CSV data
        files = csv_analysis.get("files", [csv_analysis])
        csv_data = files[0].get("sampleData", []) if files else []
        # We need ALL rows, not just samples — store full data separately
        all_rows = files[0].get("allRows") or files[0].get("sampleData", []) if files else []

        statements = self._build_cypher(design, all_rows)

        result = {
            "rawResponse": raw_response,
            "design": design,
            "statements": statements,
            "constraintStatements": [s for s in statements if "CONSTRAINT" in s.upper()],
            "nodeStatements": [s for s in statements if "UNWIND" in s.upper()],
            "indexStatements": [s for s in statements if "INDEX" in s.upper()],
            "relationshipStatements": [s for s in statements if "MATCH" in s.upper() and "UNWIND" not in s.upper()],
            "totalStatements": len(statements),
        }

        logger.info("Generated %d Cypher statements from design", len(statements))
        return result

    def _parse_design(self, raw: str) -> Dict[str, Any]:
        """Extract JSON from LLM response."""
        try:
            # Strip markdown fences
            cleaned = re.sub(r"```(?:json)?\s*\n?", "", raw)
            cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE).strip()
            return json.loads(cleaned)
        except (json.JSONDecodeError, Exception) as e:
            logger.error("Failed to parse LLM design JSON: %s", e)
            # Try to find JSON in the response
            match = re.search(r'\{[\s\S]*\}', raw)
            if match:
                try:
                    return json.loads(match.group())
                except Exception:
                    pass
            return None

    def _fallback_design(self, csv_analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Build a basic design from CSV analysis when LLM fails."""
        files = csv_analysis.get("files", [csv_analysis])
        if not files:
            return {"nodeLabel": "IMPORTED", "idColumn": None, "properties": [], "relationships": []}

        f = files[0]
        label = f.get("suggestedLabel", "IMPORTED").upper()
        id_cols = f.get("idColumns", [])
        id_col = id_cols[0] if id_cols else None

        properties = []
        for col in f.get("columns", []):
            properties.append({
                "csvColumn": col["name"],
                "neo4jProp": col["name"],
                "type": col.get("inferredType", "string"),
            })

        return {
            "nodeLabel": label,
            "idColumn": id_col,
            "properties": properties,
            "relationships": [],
        }

    def _build_cypher(self, design: Dict[str, Any], rows: List[Dict] = None) -> List[str]:
        """Build reliable Cypher statements from the design."""
        statements = []
        label = design.get("nodeLabel", "IMPORTED")
        id_col = design.get("idColumn")
        properties = design.get("properties", [])
        relationships = design.get("relationships", [])

        # 1. Constraint
        if id_col:
            prop_name = id_col
            for p in properties:
                if p.get("csvColumn") == id_col:
                    prop_name = p.get("neo4jProp", id_col)
                    break
            statements.append(
                f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{prop_name} IS UNIQUE"
            )

        # 2. Node creation with UNWIND
        prop_parts = []
        for p in properties:
            csv_col = p["csvColumn"]
            neo4j_prop = p.get("neo4jProp", csv_col)
            ptype = p.get("type", "string")

            if ptype == "integer":
                prop_parts.append(f"{neo4j_prop}: toInteger(row.{csv_col})")
            elif ptype == "float":
                prop_parts.append(f"{neo4j_prop}: toFloat(row.{csv_col})")
            elif ptype == "datetime":
                prop_parts.append(f"{neo4j_prop}: datetime(row.{csv_col})")
            elif ptype == "boolean":
                prop_parts.append(f"{neo4j_prop}: toBoolean(row.{csv_col})")
            else:
                prop_parts.append(f"{neo4j_prop}: row.{csv_col}")

        props_str = ", ".join(prop_parts)

        if id_col:
            id_prop = id_col
            for p in properties:
                if p.get("csvColumn") == id_col:
                    id_prop = p.get("neo4jProp", id_col)
                    break
            id_type = "string"
            for p in properties:
                if p.get("csvColumn") == id_col:
                    id_type = p.get("type", "string")
                    break
            id_val = f"toInteger(row.{id_col})" if id_type == "integer" else f"row.{id_col}"
            statements.append(
                f"UNWIND $rows AS row "
                f"MERGE (n:{label} {{{id_prop}: {id_val}}}) "
                f"SET n += {{{props_str}}}"
            )
        else:
            statements.append(
                f"UNWIND $rows AS row "
                f"CREATE (n:{label} {{{props_str}}})"
            )

        # 3. Relationships to existing nodes
        for rel in relationships:
            rel_type = rel.get("type", "RELATED_TO")
            target_label = rel.get("targetLabel")
            source_key = rel.get("sourceKey")
            target_key = rel.get("targetKey")

            if not all([target_label, source_key, target_key]):
                continue

            # Figure out the type conversion for the key
            source_type = "string"
            for p in properties:
                if p.get("csvColumn") == source_key or p.get("neo4jProp") == source_key:
                    source_type = p.get("type", "string")
                    break

            statements.append(
                f"MATCH (a:{label}), (b:{target_label}) "
                f"WHERE a.{source_key} = b.{target_key} "
                f"CREATE (a)-[:{rel_type}]->(b)"
            )

        return statements

    def _get_existing_schema(self) -> str:
        """Build existing schema description for LLM."""
        try:
            labels = self.neo4j.get_node_labels()
            skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_", "Resource", "RULE")
            labels = [l for l in labels if not any(l.startswith(p) for p in skip)]

            if not labels:
                return "DATABASE IS EMPTY — no existing nodes."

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
                        f"RETURN labels(a)[0] AS f, labels(b)[0] AS t LIMIT 1"
                    )
                    if info:
                        lines.append(f"(:{info['f']})-[:{rel}]->(:{info['t']})")
                except Exception:
                    pass

            return "\n".join(lines)
        except Exception as e:
            logger.warning("Could not get existing schema: %s", e)
            return "Could not read existing schema."
