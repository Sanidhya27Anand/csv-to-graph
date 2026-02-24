"""
Health Monitor (Phase 6).
Aggregates health status from all system components.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict

from backend.core.neo4j_client import Neo4jClient
from backend.core.n10s_manager import N10sManager
from backend.context_manager.context_cache import ContextCache

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class HealthMonitor:
    """Monitors health of all system components."""

    def check_all(self) -> Dict[str, Any]:
        """Run health checks on all components."""
        components = {}

        # Neo4j
        try:
            neo4j = Neo4jClient()
            components["neo4j"] = neo4j.health_check()
        except Exception as e:
            components["neo4j"] = {"status": "DOWN", "error": str(e)}

        # n10s
        try:
            n10s = N10sManager()
            components["n10s"] = n10s.health_check()
        except Exception as e:
            components["n10s"] = {"status": "DOWN", "error": str(e)}

        # Context cache
        try:
            cache = ContextCache()
            components["contextCache"] = cache.get_status()
        except Exception as e:
            components["contextCache"] = {"status": "DOWN", "error": str(e)}

        # Scheduler
        try:
            from backend.orchestrator.scheduler import _scheduler
            if _scheduler and _scheduler.running:
                jobs = _scheduler.get_jobs()
                components["scheduler"] = {
                    "status": "ACTIVE",
                    "jobCount": len(jobs),
                    "nextRun": str(jobs[0].next_run_time) if jobs else None,
                }
            else:
                components["scheduler"] = {"status": "INACTIVE"}
        except Exception:
            components["scheduler"] = {"status": "INACTIVE"}

        # LLM
        components["llm"] = {
            "status": "CONFIGURED" if config.HF_API_TOKEN else "NOT_CONFIGURED",
            "model": config.MODEL_1_NAME,
        }

        # Overall
        statuses = [
            c.get("status", "UNKNOWN")
            for c in components.values()
            if isinstance(c, dict)
        ]
        critical_down = any(s == "DOWN" for s in statuses)
        overall = "DEGRADED" if critical_down else "HEALTHY"

        return {
            "status": overall,
            "components": components,
            "lastCheck": datetime.now(timezone.utc).isoformat(),
        }
