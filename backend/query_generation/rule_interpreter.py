"""
Rule Interpreter.
Parses natural language billing rules into structured definitions + violation Cypher.
Key improvement: LLM prompt now includes sample data, value ranges, and relationships
so the generated violation queries actually match the real data.
"""

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from backend.core.llm_client import LLMClient
from backend.core.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

INTERPRET_SYSTEM_PROMPT = """You are a healthcare billing compliance expert and Neo4j Cypher query generator.
Interpret the billing rule and generate a READ-ONLY Cypher query that finds violations.

DATABASE SCHEMA:
{schema_text}

SAMPLE DATA (showing actual values in the database):
{sample_data}

CRITICAL RULES FOR VIOLATION QUERIES:
- Generate ONLY read-only Cypher: MATCH, RETURN, WITH, WHERE, ORDER BY, LIMIT, COLLECT, COUNT, SUM
- NEVER use CREATE, DELETE, SET, MERGE, REMOVE
- Return columns: patientId, violationDate, actualValue, thresholdValue, violationMessage
- The query MUST find rows that VIOLATE the rule (exceed limits, break constraints)
- Use actual property names from the schema (case-sensitive!)
- For amounts, the charge amount property is typically 'amount' on CHARGES nodes
- For patient IDs, use 'ipid' on Patient nodes
- ALWAYS test against actual data patterns shown in samples

OUTPUT: Return ONLY valid JSON (no markdown fences):
{{
    "preview": {{
        "rule_type": "frequency|amount|time_gap|mutual_exclusion|authorization",
        "description": "Human-readable description",
        "entities": {{
            "service_ids": [],
            "service_names": [],
            "departments": [],
            "node_labels": []
        }},
        "constraints": {{
            "max_count": null,
            "max_amount": null,
            "min_gap_hours": null,
            "period": "day|visit|month",
            "excluded_services": []
        }}
    }},
    "violation_query": "MATCH (p:Patient)-[:RECEIVES]->(s:SERVICES)-[:COST]->(c:CHARGES) WHERE c.amount > 50000 RETURN p.ipid AS patientId, c.amount AS actualValue, 50000 AS thresholdValue, 'Charge exceeds $50,000' AS violationMessage"
}}"""

INTERPRET_USER_PROMPT = """Interpret this billing rule and generate a Cypher query to find violations:

Rule: {rule_text}

Return ONLY JSON."""


class RuleInterpreter:
    """Interprets natural language billing rules using LLM."""

    def __init__(self, llm_client: LLMClient = None):
        self.llm = llm_client or LLMClient()
        self.neo4j = Neo4jClient()

    def preview_rule(self, rule_text: str) -> Dict[str, Any]:
        """Preview a rule — interpret without creating."""
        schema_text = self._build_schema_text()
        sample_data = self._get_sample_data()

        system = INTERPRET_SYSTEM_PROMPT.format(
            schema_text=schema_text,
            sample_data=sample_data,
        )
        user = INTERPRET_USER_PROMPT.format(rule_text=rule_text)

        raw = self.llm.generate(
            system_prompt=system,
            user_prompt=user,
        )

        parsed = self._parse_llm_response(raw)

        return {
            "success": True,
            "preview": parsed.get("preview", {}),
            "violation_query": parsed.get("violation_query", ""),
        }

    def create_rule(self, rule_text: str, created_by: str = "user") -> Dict[str, Any]:
        """Create a rule — interpret and store in Neo4j."""
        result = self.preview_rule(rule_text)
        if not result["success"]:
            return result

        rule_id = f"RULE_{uuid.uuid4().hex[:8].upper()}"

        rule = {
            "ruleId": rule_id,
            "ruleText": rule_text,
            "ruleType": result["preview"].get("rule_type", "unknown"),
            "description": result["preview"].get("description", rule_text),
            "violationQuery": result["violation_query"],
            "isActive": True,
            "createdBy": created_by,
            "violationCount": 0,
        }

        try:
            self.neo4j.run_write(
                """
                CREATE (r:RULE {
                    ruleId: $ruleId,
                    ruleText: $ruleText,
                    ruleType: $ruleType,
                    description: $description,
                    violationQuery: $violationQuery,
                    isActive: true,
                    createdBy: $createdBy,
                    violationCount: 0,
                    createdAt: datetime()
                })
                """,
                rule,
            )
            logger.info("Rule created: %s", rule_id)
        except Exception as e:
            logger.error("Failed to store rule: %s", e)
            return {"success": False, "error": str(e)}

        return {"success": True, "ruleId": rule_id, "rule": rule}

    def get_all_rules(self) -> list:
        """Get all rules from Neo4j."""
        records = self.neo4j.run_query(
            "MATCH (r:RULE) RETURN r ORDER BY r.createdAt DESC"
        )
        rules = []
        for rec in records:
            node = rec["r"]
            rules.append({
                "ruleId": node.get("ruleId"),
                "description": node.get("description"),
                "ruleType": node.get("ruleType"),
                "ruleText": node.get("ruleText"),
                "violationQuery": node.get("violationQuery"),
                "isActive": node.get("isActive", True),
                "violationCount": node.get("violationCount", 0),
                "createdBy": node.get("createdBy"),
            })
        return rules

    def check_violations(self, rule_id: str) -> Dict[str, Any]:
        """Run a rule's violation query and return results."""
        rec = self.neo4j.run_query_single(
            "MATCH (r:RULE {ruleId: $ruleId}) RETURN r",
            {"ruleId": rule_id},
        )
        if not rec:
            return {"success": False, "error": "Rule not found"}

        rule_node = rec["r"]
        query = rule_node.get("violationQuery", "")

        if not query:
            return {"success": False, "error": "No violation query for this rule"}

        # Validate read-only
        from backend.query_generation.query_validator import QueryValidator
        validator = QueryValidator()
        is_valid, issues = validator.validate(query)
        if not is_valid:
            return {"success": False, "error": f"Query blocked: {issues}"}

        try:
            results = self.neo4j.run_query(query)
            violations = []
            for r in results:
                v = dict(r)
                violations.append({
                    "patientId": str(v.get("patientId", v.get("ipid", v.get("patient", "—")))),
                    "billno": str(v.get("billno", v.get("bill", "—"))),
                    "violationDate": str(v.get("violationDate", v.get("date", "—"))),
                    "actualValue": str(v.get("actualValue", v.get("count", v.get("amount", v.get("total", "—"))))),
                    "thresholdValue": str(v.get("thresholdValue", v.get("threshold", v.get("limit", "—")))),
                    "violationMessage": v.get("violationMessage", v.get("message", "Rule violated")),
                })

            # Update count on rule node
            self.neo4j.run_write(
                "MATCH (r:RULE {ruleId: $ruleId}) SET r.violationCount = $count, r.lastChecked = datetime()",
                {"ruleId": rule_id, "count": len(violations)},
            )

            return {
                "success": True,
                "count": len(violations),
                "violations": violations,
                "query": query,
                "rule": {"ruleId": rule_id, "description": rule_node.get("description")},
            }
        except Exception as e:
            logger.error("Violation check failed for %s: %s\nQuery: %s", rule_id, e, query)
            return {"success": False, "error": str(e), "query": query}

    def toggle_rule(self, rule_id: str, active: bool) -> Dict[str, Any]:
        try:
            self.neo4j.run_write(
                "MATCH (r:RULE {ruleId: $ruleId}) SET r.isActive = $active",
                {"ruleId": rule_id, "active": active},
            )
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete_rule(self, rule_id: str) -> Dict[str, Any]:
        try:
            self.neo4j.run_write(
                "MATCH (r:RULE {ruleId: $ruleId}) DETACH DELETE r",
                {"ruleId": rule_id},
            )
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_violations_summary(self) -> Dict[str, Any]:
        try:
            active = self.neo4j.run_query_single(
                "MATCH (r:RULE {isActive: true}) RETURN count(r) AS cnt"
            )
            total_v = self.neo4j.run_query_single(
                "MATCH (r:RULE) RETURN sum(r.violationCount) AS total"
            )
            return {
                "success": True,
                "activeRules": active["cnt"] if active else 0,
                "totalViolations": total_v["total"] if total_v and total_v["total"] else 0,
            }
        except Exception:
            return {"success": True, "activeRules": 0, "totalViolations": 0}

    def _build_schema_text(self) -> str:
        """Build detailed schema with properties AND relationships."""
        try:
            labels = self.neo4j.get_node_labels()
            skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_", "RULE", "Resource")
            labels = [l for l in labels if not any(l.startswith(p) for p in skip)]

            lines = ["NODE TYPES:"]
            for label in labels:
                props = self.neo4j.get_node_properties(label)
                count = self.neo4j.get_node_count(label)
                lines.append(f"  (:{label}) — {count} nodes, properties: {props}")

            lines.append("\nRELATIONSHIPS:")
            rels = self.neo4j.get_relationship_types()
            for rel in rels:
                try:
                    info = self.neo4j.run_query_single(
                        f"MATCH (a)-[r:`{rel}`]->(b) "
                        f"RETURN labels(a)[0] AS f, labels(b)[0] AS t, count(r) AS cnt LIMIT 1"
                    )
                    if info:
                        lines.append(f"  (:{info['f']})-[:{rel}]->(:{info['t']}) — {info['cnt']} relationships")
                except Exception:
                    pass

            return "\n".join(lines)
        except Exception as e:
            return f"Schema unavailable: {e}"

    def _get_sample_data(self) -> str:
        """Get sample data with value ranges so the LLM knows what actual data looks like."""
        try:
            lines = []

            # Sample patient
            patient = self.neo4j.run_query(
                "MATCH (p:Patient) RETURN p LIMIT 2"
            )
            if patient:
                lines.append("SAMPLE Patient nodes:")
                for p in patient:
                    lines.append(f"  {dict(p['p'])}")

            # Sample charges with value ranges
            charge_range = self.neo4j.run_query_single(
                "MATCH (c:CHARGES) RETURN min(c.amount) AS minAmt, max(c.amount) AS maxAmt, "
                "avg(c.amount) AS avgAmt, count(c) AS total"
            )
            if charge_range:
                lines.append(f"\nCHARGES value ranges:")
                lines.append(f"  amount: min={charge_range['minAmt']}, max={charge_range['maxAmt']}, "
                             f"avg={charge_range['avgAmt']}, total={charge_range['total']}")

            # Sample full path: Patient -> SERVICES -> CHARGES
            path_sample = self.neo4j.run_query(
                "MATCH (p:Patient)-[r1]->(s:SERVICES)-[r2]->(c:CHARGES) "
                "RETURN p.ipid AS ipid, type(r1) AS rel1, s.servicename AS service, "
                "type(r2) AS rel2, c.amount AS amount, c.itemname AS item "
                "LIMIT 3"
            )
            if path_sample:
                lines.append(f"\nSAMPLE PATHS (Patient→Service→Charge):")
                for row in path_sample:
                    lines.append(f"  Patient {row['ipid']} -[{row['rel1']}]-> "
                                 f"{row['service']} -[{row['rel2']}]-> "
                                 f"${row['amount']} ({row['item']})")

            # Sample services
            services = self.neo4j.run_query(
                "MATCH (s:SERVICES) RETURN s.servicename AS name, s.serviceid AS id LIMIT 5"
            )
            if services:
                lines.append(f"\nSAMPLE SERVICES: {[s['name'] for s in services]}")

            # Sample departments
            depts = self.neo4j.run_query(
                "MATCH (d:DEPARTMENT) RETURN d.departmentname AS name LIMIT 5"
            )
            if depts:
                lines.append(f"DEPARTMENTS: {[d['name'] for d in depts]}")

            return "\n".join(lines) if lines else "No sample data available"
        except Exception as e:
            logger.warning("Could not get sample data: %s", e)
            return f"Sample data unavailable: {e}"

    def _parse_llm_response(self, raw: str) -> Dict[str, Any]:
        """Parse JSON from LLM response."""
        cleaned = re.sub(r"```(?:json)?\s*\n?", "", raw)
        cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE).strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass
            logger.error("Failed to parse LLM response: %s", cleaned[:300])
            return {
                "preview": {
                    "rule_type": "unknown",
                    "description": "Failed to interpret rule",
                    "entities": {"service_ids": [], "service_names": [], "departments": [], "node_labels": []},
                    "constraints": {},
                },
                "violation_query": "",
            }
