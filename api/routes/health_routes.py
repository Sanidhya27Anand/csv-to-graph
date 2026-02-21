"""
Health check API routes.
Provides system health status for all components — LIVE checks, not hardcoded.
"""

import logging
from datetime import datetime, timezone
from flask import Blueprint, jsonify

from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

health_bp = Blueprint("health", __name__)


@health_bp.route("/api/health", methods=["GET"])
def get_system_health():
    """Return health status of all system components — live checks."""
    neo4j_health = {"status": "UNKNOWN"}
    n10s_health = {"status": "UNKNOWN"}

    try:
        neo4j_client = Neo4jClient()
        neo4j_health = neo4j_client.health_check()
    except Exception as e:
        neo4j_health = {"status": "DOWN", "error": str(e)}

    try:
        n10s_mgr = N10sManager()
        n10s_health = n10s_mgr.health_check()
    except Exception as e:
        n10s_health = {"status": "DOWN", "error": str(e)}

    # Schema Detector — check if module imports and can detect
    schema_detector_status = "DOWN"
    try:
        from backend.schema_manager.schema_detector import SchemaDetector
        SchemaDetector()  # Just verify it can instantiate
        schema_detector_status = "ACTIVE"
    except Exception:
        schema_detector_status = "DOWN"

    # Ontology Updater — check if module loads and TTL file exists
    ontology_updater_status = "DOWN"
    try:
        from backend.ontology_manager.ontology_updater import OntologyUpdater
        OntologyUpdater()
        if config.TTL_FILE_PATH.exists():
            ontology_updater_status = "ACTIVE"
        else:
            ontology_updater_status = "NO_TTL"
    except Exception:
        ontology_updater_status = "DOWN"

    # Context Builder — check if module loads
    context_builder_status = "DOWN"
    try:
        from backend.context_manager.context_builder import ContextBuilder
        ContextBuilder()
        context_builder_status = "ACTIVE"
    except Exception:
        context_builder_status = "DOWN"

    # LLM Query Gen — check if API token configured
    llm_status = "DOWN"
    try:
        from backend.query_generation.query_generator_llm import QueryGeneratorLLM
        if config.HF_API_TOKEN and config.MODEL_1_URL:
            llm_status = "ACTIVE"
        else:
            llm_status = "NOT_CONFIGURED"
    except Exception:
        llm_status = "DOWN"

    # Scheduler
    scheduler_status = "INACTIVE"
    try:
        from backend.orchestrator.scheduler import _scheduler
        if _scheduler and _scheduler.running:
            scheduler_status = "ACTIVE"
    except Exception:
        pass

    components = {
        "neo4j": neo4j_health.get("status", "UNKNOWN"),
        "n10s": n10s_health.get("status", "UNKNOWN"),
        "schemaDetector": schema_detector_status,
        "ontologyUpdater": ontology_updater_status,
        "contextBuilder": context_builder_status,
        "llmQueryGen": llm_status,
        "scheduler": scheduler_status,
    }

    # Overall: HEALTHY if no critical components are DOWN
    critical = ["neo4j", "schemaDetector", "contextBuilder", "llmQueryGen"]
    any_down = any(components.get(c) == "DOWN" for c in critical)
    overall = "DEGRADED" if any_down else "HEALTHY"

    return jsonify({
        "success": True,
        "status": overall,
        "components": components,
        "details": {
            "neo4j": neo4j_health,
            "n10s": n10s_health,
        },
        "lastCheck": datetime.now(timezone.utc).isoformat(),
    })
