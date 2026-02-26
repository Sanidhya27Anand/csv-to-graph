"""
Query Generator API Routes.
Endpoints for the Text-to-Cypher query generator page.
Serves schema, ontology, TTL data and handles query generation.
"""

import logging
from pathlib import Path
from flask import Blueprint, jsonify, request

from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager
from backend.query_generation.query_generator_llm import QueryGeneratorLLM
from backend.query_generation.query_validator import QueryValidator
from backend.query_generation.query_executor import QueryExecutor

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

query_bp = Blueprint("query", __name__)


@query_bp.route("/api/schema", methods=["GET"])
def get_schema_text():
    """Return schema as readable text for the query generator page."""
    try:
        neo4j = Neo4jClient()
        labels = neo4j.get_node_labels()
        skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_")
        labels = [l for l in labels if not any(l.startswith(p) for p in skip)]

        lines = ["=== NEO4J SCHEMA ===", ""]

        for label in labels:
            props = neo4j.get_node_properties(label)
            count = neo4j.get_node_count(label)
            lines.append(f"(:{label}) — {count} nodes")
            lines.append(f"  Properties: {', '.join(props)}")
            lines.append("")

        rels = neo4j.get_relationship_types()
        lines.append("=== RELATIONSHIPS ===")
        for rel in rels:
            info = neo4j.run_query_single(
                f"MATCH (a)-[r:`{rel}`]->(b) "
                f"RETURN labels(a)[0] AS f, labels(b)[0] AS t, count(r) AS cnt"
            )
            if info:
                lines.append(f"(:{info['f']})-[:{rel}]->(:{info['t']}) — {info['cnt']}")

        return jsonify({"schema_text": "\n".join(lines)})
    except Exception as e:
        return jsonify({"schema_text": f"Error: {e}"})


@query_bp.route("/api/ontology", methods=["GET"])
def get_ontology_data():
    """Return structured ontology for the query generator page."""
    try:
        n10s = N10sManager()
        summary = n10s.get_ontology_summary()

        # Format classes with neo4j labels
        classes = []
        for c in summary.get("classes", []):
            classes.append({
                "label": c.get("label", ""),
                "name": c.get("label", ""),
                "uri": c.get("uri", ""),
                "neo4j_label": c.get("neo4jLabel", c.get("label", "")),
                "parent": c.get("parent", ""),
            })

        # Format object properties
        obj_props = []
        for p in summary.get("properties", []):
            if p.get("type") == "object":
                obj_props.append({
                    "label": p.get("label", ""),
                    "name": p.get("label", ""),
                    "domain": p.get("domain", ""),
                    "range": p.get("range", ""),
                    "neo4j_relationship": p.get("neo4jLabel", p.get("label", "")),
                })

        # Format synonyms
        synonyms = {}
        for label, syns in summary.get("synonyms", {}).items():
            syn_list = syns if isinstance(syns, list) else [syns]
            for s in syn_list:
                synonyms[s] = {
                    "ontology_class": label,
                    "neo4j_label": label,
                }

        return jsonify({
            "classes": classes,
            "object_properties": obj_props,
            "synonyms": synonyms,
        })
    except Exception as e:
        logger.error("Ontology load failed: %s", e)
        return jsonify({"classes": [], "object_properties": [], "synonyms": {}})


@query_bp.route("/api/ttl", methods=["GET"])
def get_ttl_content():
    """Return raw TTL file content."""
    try:
        if config.TTL_FILE_PATH.exists():
            return jsonify({"ttl_content": config.TTL_FILE_PATH.read_text()})
        return jsonify({"ttl_content": "TTL file not found"})
    except Exception as e:
        return jsonify({"ttl_content": f"Error: {e}"})


@query_bp.route("/api/compare", methods=["POST"])
def compare_query():
    """
    Generate and execute a Cypher query from natural language.
    Returns results in the comparison format the frontend expects.
    """
    body = request.get_json() or {}
    question = body.get("question", "")

    if not question:
        return jsonify({"error": "No question provided", "results": {}}), 400

    generator = QueryGeneratorLLM()
    validator = QueryValidator()
    executor = QueryExecutor()

    results = {}

    # Model 1: DeepSeek-V3
    try:
        gen_result = generator.generate(question)
        cypher = gen_result["cypher"]
        is_valid, issues = validator.validate(cypher)

        if is_valid:
            exec_result = executor.execute(cypher)
            results["deepseek_v3"] = {
                "model_name": gen_result["model_name"],
                "cypher": cypher,
                "valid": True,
                "data": exec_result.get("data", []),
                "row_count": exec_result.get("row_count", 0),
                "latency_ms": gen_result["latency_ms"] + exec_result.get("latency_ms", 0),
                "error": exec_result.get("error"),
            }
        else:
            results["deepseek_v3"] = {
                "model_name": gen_result["model_name"],
                "cypher": cypher,
                "valid": False,
                "data": [],
                "row_count": 0,
                "latency_ms": gen_result["latency_ms"],
                "error": f"Validation failed: {'; '.join(issues)}",
            }
    except Exception as e:
        logger.error("Query generation failed: %s", e)
        results["deepseek_v3"] = {
            "model_name": "DeepSeek-V3",
            "cypher": "",
            "valid": False,
            "data": [],
            "row_count": 0,
            "latency_ms": 0,
            "error": str(e),
        }

    # Model 2: Direct schema query (baseline comparison)
    try:
        import time
        start = time.time()
        simple_cypher = _generate_simple_query(question)
        is_valid2, _ = validator.validate(simple_cypher)

        if is_valid2 and simple_cypher:
            exec2 = executor.execute(simple_cypher)
            latency = int((time.time() - start) * 1000)
            results["simple_match"] = {
                "model_name": "Direct Schema Match",
                "cypher": simple_cypher,
                "valid": True,
                "data": exec2.get("data", []),
                "row_count": exec2.get("row_count", 0),
                "latency_ms": latency,
                "error": exec2.get("error"),
            }
        else:
            results["simple_match"] = {
                "model_name": "Direct Schema Match",
                "cypher": simple_cypher or "N/A",
                "valid": False,
                "data": [],
                "row_count": 0,
                "latency_ms": 0,
                "error": "Could not generate simple query for this question",
            }
    except Exception as e:
        results["simple_match"] = {
            "model_name": "Direct Schema Match",
            "cypher": "",
            "valid": False,
            "data": [],
            "row_count": 0,
            "latency_ms": 0,
            "error": str(e),
        }

    return jsonify({"results": results})


def _generate_simple_query(question: str) -> str:
    """Generate a simple fallback query based on keywords in the question."""
    q = question.lower()
    if "patient" in q and "service" in q:
        return "MATCH (p:Patient)-[:RECEIVES]->(s:SERVICES) RETURN p.ipid AS patient, s.servicename AS service LIMIT 20"
    elif "department" in q and "charge" in q:
        return "MATCH (d:DEPARTMENT)-[:PROVIDES]->(s:SERVICES)-[:COST]->(c:CHARGES) RETURN d.departmentname AS department, sum(c.amount) AS total ORDER BY total DESC LIMIT 10"
    elif "patient" in q:
        return "MATCH (p:Patient) RETURN p LIMIT 20"
    elif "service" in q:
        return "MATCH (s:SERVICES) RETURN s.servicename AS service, s.serviceid AS id LIMIT 20"
    elif "department" in q:
        return "MATCH (d:DEPARTMENT) RETURN d.departmentname AS department LIMIT 20"
    elif "charge" in q or "cost" in q or "expensive" in q:
        return "MATCH (c:CHARGES) RETURN c.itemname AS item, c.amount AS amount ORDER BY c.amount DESC LIMIT 20"
    return ""
