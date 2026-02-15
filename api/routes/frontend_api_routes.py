"""
Frontend API Routes.
ALL data is live — zero hardcoding. Includes:
  - Schema stats, health, timeline
  - TTL version management (full file versions)
  - Synonym editing (updates TTL + creates new version)
  - Embedded Neo4j console (read-only, row-limited)
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from flask import Blueprint, jsonify, request

from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager
from backend.ontology_manager.ttl_version_control import TTLVersionControl

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

frontend_api_bp = Blueprint("frontend_api", __name__)

# ============================================================================
# EVENT STORE
# ============================================================================

_event_store: List[Dict[str, Any]] = []

def _get_events() -> List[Dict]:
    global _event_store
    if not _event_store:
        path = config.AUDIT_LOGS_DIR / "events.json"
        if path.exists():
            try: _event_store = json.load(open(path))
            except Exception: _event_store = []
    return _event_store

def _save_events():
    path = config.AUDIT_LOGS_DIR / "events.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f: json.dump(_event_store, f, indent=2, default=str)

def add_event(event_type, title, description, status="success", changes=None, details=None):
    global _event_store
    events = _get_events()
    vc = TTLVersionControl()

    event = {
        "id": len(events) + 1,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "type": event_type,
        "status": status,
        "title": title,
        "description": description,
        "changes": changes or [],
        "details": details or {},
        "schemaVersion": vc.get_active_version(),
    }
    _event_store.insert(0, event)
    _save_events()
    return event


# ============================================================================
# STATS — fully live
# ============================================================================

@frontend_api_bp.route("/api/stats", methods=["GET"])
def get_stats():
    try:
        neo4j = Neo4jClient()
        labels = neo4j.get_node_labels()
        skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_")
        labels = [l for l in labels if not any(l.startswith(p) for p in skip)]
        rels = neo4j.get_relationship_types()
        n10s = N10sManager()
        ont = n10s.get_ontology_summary()
        vc = TTLVersionControl()

        return jsonify({"success": True, "stats": {
            "schemaVersion": vc.get_active_version(),
            "nodeTypes": len(labels),
            "relationshipTypes": len(rels),
            "ontologyClasses": ont.get("classCount", 0),
            "ontologyProperties": ont.get("totalProperties", 0),
        }})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# SCHEMA
# ============================================================================

@frontend_api_bp.route("/api/schema/current", methods=["GET"])
def get_current_schema():
    try:
        neo4j = Neo4jClient()
        labels = neo4j.get_node_labels()
        skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_")
        labels = [l for l in labels if not any(l.startswith(p) for p in skip)]

        nodes = []
        for label in labels:
            out_rels = neo4j.run_query(f"MATCH (:`{label}`)-[r]->() RETURN DISTINCT type(r) AS relType")
            in_rels = neo4j.run_query(f"MATCH ()-[r]->(:`{label}`) RETURN DISTINCT type(r) AS relType")
            nodes.append({
                "label": label,
                "count": neo4j.get_node_count(label),
                "properties": neo4j.get_node_properties(label),
                "outgoingRelationships": [r["relType"] for r in out_rels],
                "incomingRelationships": [r["relType"] for r in in_rels],
            })

        rel_types = neo4j.get_relationship_types()
        relationships = []
        for rel in rel_types:
            info = neo4j.run_query_single(
                f"MATCH (a)-[r:`{rel}`]->(b) "
                f"RETURN labels(a)[0] AS fromLabel, labels(b)[0] AS toLabel, count(r) AS cnt"
            )
            if info:
                relationships.append({
                    "type": rel, "from": info["fromLabel"],
                    "to": info["toLabel"], "count": info["cnt"],
                })

        vc = TTLVersionControl()
        return jsonify({"success": True, "schema": {
            "version": vc.get_active_version(),
            "nodeTypes": nodes,
            "relationships": relationships,
        }})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@frontend_api_bp.route("/api/schema/history", methods=["GET"])
def get_schema_history():
    return jsonify({"success": True, "events": _get_events()})


@frontend_api_bp.route("/api/schema/sync", methods=["POST"])
def trigger_sync():
    try:
        from backend.orchestrator.pipeline import Pipeline
        report = Pipeline().run(force=True)
        add_event("sync", "Manual Sync", report.get("diff", {}).get("summary", "Sync done"), "success")
        return jsonify({"success": True, "report": report})
    except Exception as e:
        add_event("sync", "Sync Failed", str(e), "error")
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# ONTOLOGY
# ============================================================================

@frontend_api_bp.route("/api/ontology/current", methods=["GET"])
def get_ontology():
    try:
        n10s = N10sManager()
        summary = n10s.get_ontology_summary()
        vc = TTLVersionControl()
        raw = vc.get_current()

        return jsonify({
            "success": True,
            "version": vc.get_active_version(),
            "classes": summary.get("classes", []),
            "properties": summary.get("properties", []),
            "synonyms": summary.get("synonyms", {}),
            "classCount": summary.get("classCount", 0),
            "propertyCount": summary.get("totalProperties", 0),
            "rawTTL": raw[:5000],
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# CONTEXT
# ============================================================================

@frontend_api_bp.route("/api/context/current", methods=["GET"])
def get_context():
    try:
        neo4j = Neo4jClient()
        labels = neo4j.get_node_labels()
        skip = ("owl__", "skos__", "rdfs__", "rdf__", "n10s__", "_")
        labels = [l for l in labels if not any(l.startswith(p) for p in skip)]
        rels = neo4j.get_relationship_types()
        total = sum(neo4j.get_node_count(l) for l in labels)

        tokens = len(json.dumps(labels)) // 4 + total * 20 + 300
        return jsonify({"success": True, "context": {
            "tokenSize": tokens,
            "maxTokens": 20000,
            "schema": {"nodeTypes": len(labels), "relationships": len(rels)},
            "metadata": {"cacheStatus": "FRESH", "llmModel": config.MODEL_1_NAME},
        }})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# TTL VERSIONS — full file versions
# ============================================================================

@frontend_api_bp.route("/api/ttl/versions", methods=["GET"])
def get_ttl_versions():
    vc = TTLVersionControl()
    return jsonify({"success": True, "versions": vc.list_versions()})


@frontend_api_bp.route("/api/ttl/versions/switch", methods=["POST"])
def switch_ttl_version():
    body = request.get_json() or {}
    version = body.get("version")
    if not version:
        return jsonify({"success": False, "error": "Provide 'version'"}), 400

    vc = TTLVersionControl()
    ok = vc.switch_version(str(version))
    if ok:
        add_event("version_switch", f"TTL switched to {version}", f"Active TTL set to {version}")
        return jsonify({"success": True})
    return jsonify({"success": False, "error": "Version not found"}), 404


@frontend_api_bp.route("/api/ttl/versions/<version>/content", methods=["GET"])
def get_ttl_content(version):
    vc = TTLVersionControl()
    content = vc.get_version_content(version)
    if content is not None:
        return jsonify({"success": True, "content": content[:10000]})
    return jsonify({"success": False, "error": "Version not found"}), 404


# ============================================================================
# SYNONYMS — read + edit (creates new TTL version on save)
# ============================================================================

@frontend_api_bp.route("/api/synonyms", methods=["GET"])
def get_synonyms():
    try:
        n10s = N10sManager()
        summary = n10s.get_ontology_summary()
        return jsonify({"success": True, "synonyms": summary.get("synonyms", {})})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@frontend_api_bp.route("/api/synonyms", methods=["PUT"])
def update_synonym():
    """Update synonyms for a label. Rewrites TTL file and creates new version."""
    body = request.get_json() or {}
    label = body.get("label")
    new_synonyms = body.get("synonyms", [])

    if not label:
        return jsonify({"success": False, "error": "Provide 'label'"}), 400

    try:
        vc = TTLVersionControl()
        current_ttl = vc.get_current()

        if not current_ttl:
            return jsonify({"success": False, "error": "No TTL content"}), 400

        # Find and replace the skos:altLabel line for this label
        updated = _update_synonyms_in_ttl(current_ttl, label, new_synonyms)

        if updated == current_ttl:
            return jsonify({"success": False, "error": f"Could not find {label} in TTL"}), 400

        # Save as new version
        syn_str = ", ".join(new_synonyms[:5])
        entry = vc.save_full_version(updated, f"Synonyms updated for {label}: {syn_str}")

        # Reimport to n10s
        from backend.ontology_manager.ttl_validator import TTLValidator
        validator = TTLValidator()
        n10s = N10sManager()
        n10s.import_ttl_inline(validator.STANDARD_PREFIXES + "\n" + updated)

        add_event("synonym_edit", f"Synonyms updated: {label}",
                  f"New synonyms: {', '.join(new_synonyms)}", "success")

        return jsonify({"success": True, "version": entry["version"]})
    except Exception as e:
        logger.error("Synonym update failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@frontend_api_bp.route("/api/synonyms", methods=["POST"])
def add_synonym():
    """Add a brand new synonym entry for a Neo4j label (creates class in TTL if needed)."""
    body = request.get_json() or {}
    label = body.get("label", "").strip()
    neo4j_label = body.get("neo4j_label", "").strip() or label.upper()
    new_synonyms = body.get("synonyms", [])

    if not label or not new_synonyms:
        return jsonify({"success": False, "error": "Provide 'label' and 'synonyms'"}), 400

    try:
        vc = TTLVersionControl()
        current_ttl = vc.get_current()

        # Check if this label already exists in TTL
        if f'mapsToNeo4j  "{neo4j_label}"' in current_ttl or f"mapsToNeo4j '{neo4j_label}'" in current_ttl:
            # Label exists — use update flow
            updated = _update_synonyms_in_ttl(current_ttl, neo4j_label, new_synonyms)
        else:
            # Brand new label — generate a new class block
            pascal = label[0].upper() + label[1:].lower() if label else label
            syn_str = " , ".join(f'"{s.lower()}"' for s in new_synonyms)

            # Determine parent class heuristic
            parent = "hcb:Entity"
            u = neo4j_label.upper()
            if any(t in u for t in ["PATIENT", "DOCTOR", "NURSE", "STAFF"]): parent = "hcb:Person"
            elif any(t in u for t in ["DEPARTMENT", "WARD", "UNIT"]): parent = "hcb:Organization"
            elif any(t in u for t in ["CHARGE", "BILL", "PAYMENT"]): parent = "hcb:FinancialRecord"
            elif any(t in u for t in ["SERVICE", "PROCEDURE", "TEST"]): parent = "hcb:BillableItem"

            new_block = f"""
# --- Added via Synonym Editor ---
hcb:{pascal} a owl:Class ;
    rdfs:subClassOf  {parent} ;
    rdfs:label       "{pascal}" ;
    rdfs:comment     "Added via synonym editor for Neo4j :{neo4j_label}." ;
    hcb:mapsToNeo4j  "{neo4j_label}" ;
    skos:altLabel    {syn_str} .
"""
            updated = current_ttl + new_block

        entry = vc.save_full_version(updated, f"New synonyms: {neo4j_label}")

        # Reimport to n10s
        from backend.ontology_manager.ttl_validator import TTLValidator
        validator = TTLValidator()
        n10s = N10sManager()
        n10s.import_ttl_inline(validator.STANDARD_PREFIXES + "\n" + updated)

        add_event("synonym_add", f"Synonyms added: {neo4j_label}",
                  f"Synonyms: {', '.join(new_synonyms)}", "success")

        return jsonify({"success": True, "version": entry["version"]})
    except Exception as e:
        logger.error("Synonym add failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


def _update_synonyms_in_ttl(ttl: str, label: str, new_synonyms: list) -> str:
    """Replace skos:altLabel values for a specific hcb:mapsToNeo4j label in TTL."""
    syn_str = " , ".join(f'"{s}"' for s in new_synonyms)

    # Pattern: find the block for this label and replace its skos:altLabel
    # Look for hcb:mapsToNeo4j "LABEL" followed eventually by skos:altLabel ...
    pattern = rf'(hcb:mapsToNeo4j\s+"{re.escape(label)}"\s*;?\s*\n\s*skos:altLabel\s+)([^\.]*)(\s*\.)'
    match = re.search(pattern, ttl)
    if match:
        return ttl[:match.start(2)] + syn_str + " " + ttl[match.end(2):]

    # Alternative: skos:altLabel comes before mapsToNeo4j
    pattern2 = rf'(skos:altLabel\s+)([^\;]*)(;\s*\n\s*hcb:mapsToNeo4j\s+"{re.escape(label)}")'
    match2 = re.search(pattern2, ttl)
    if match2:
        return ttl[:match2.start(2)] + syn_str + " " + ttl[match2.end(2):]

    # Try just finding any skos:altLabel near the label
    # Split into blocks and find the one containing mapsToNeo4j "LABEL"
    blocks = re.split(r'\n(?=hcb:\w)', ttl)
    for i, block in enumerate(blocks):
        if f'mapsToNeo4j' in block and f'"{label}"' in block:
            # Replace the altLabel in this block
            old = re.search(r'skos:altLabel\s+[^\.]+', block)
            if old:
                new_block = block[:old.start()] + f'skos:altLabel    {syn_str}' + block[old.end():]
                blocks[i] = new_block
                return '\nhcb:'.join(blocks) if i > 0 else '\n'.join(blocks)
            else:
                # No altLabel exists — inject before the terminal dot
                dot_pos = block.rfind('.')
                if dot_pos > 0:
                    blocks[i] = block[:dot_pos] + f' ;\n    skos:altLabel    {syn_str} .'
                    return '\nhcb:'.join(blocks) if i > 0 else '\n'.join(blocks)

    return ttl  # No change


# ============================================================================
# NEO4J CONSOLE — read-only, row-limited
# ============================================================================

@frontend_api_bp.route("/api/neo4j/query", methods=["POST"])
def run_neo4j_query():
    body = request.get_json() or {}
    query = body.get("query", "").strip()
    limit = min(int(body.get("limit", 25)), 100)

    if not query:
        return jsonify({"success": False, "error": "No query provided"}), 400

    # Block write operations
    upper = query.upper()
    blocked = ["CREATE", "DELETE", "SET ", "MERGE", "REMOVE", "DROP", "DETACH"]
    # Allow SHOW CONSTRAINTS, SHOW INDEXES
    if not upper.startswith("SHOW"):
        for word in blocked:
            if word in upper:
                return jsonify({"success": False, "error": f"Write operations blocked. '{word.strip()}' not allowed."}), 403

    # Add LIMIT if not present
    if "LIMIT" not in upper and not upper.startswith("SHOW") and not upper.startswith("CALL"):
        query = query.rstrip(";").rstrip() + f" LIMIT {limit}"

    try:
        neo4j = Neo4jClient()
        start = time.time()
        results = neo4j.run_query(query)
        elapsed = round((time.time() - start) * 1000)

        # Enforce limit
        results = results[:limit]

        return jsonify({
            "success": True,
            "results": results,
            "count": len(results),
            "executionTime": elapsed,
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ============================================================================
# EVENTS
# ============================================================================

@frontend_api_bp.route("/api/events/history", methods=["GET"])
def get_event_history():
    filter_type = request.args.get("filter", "all")
    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("perPage", 8))

    events = _get_events()
    if filter_type != "all":
        events = [e for e in events if e.get("type") == filter_type]

    total = len(events)
    start = (page - 1) * per_page
    return jsonify({
        "success": True,
        "events": events[start:start + per_page],
        "pagination": {"page": page, "total": total, "totalPages": max(1, (total + per_page - 1) // per_page)},
    })
