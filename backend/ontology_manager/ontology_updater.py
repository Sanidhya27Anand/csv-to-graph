"""
Ontology Updater (Phase 3).
Orchestrates: schema changes → LLM generates TTL → validate → import via n10s.
"""

import logging
from typing import Any, Dict, List

from backend.core.n10s_manager import N10sManager
from backend.ontology_manager.ttl_generator_llm import TTLGeneratorLLM
from backend.ontology_manager.ttl_validator import TTLValidator
from backend.ontology_manager.ttl_version_control import TTLVersionControl

logger = logging.getLogger(__name__)


class OntologyUpdater:
    """Orchestrates the full ontology update pipeline."""

    def __init__(self):
        self.generator = TTLGeneratorLLM()
        self.validator = TTLValidator()
        self.version_control = TTLVersionControl()
        self.n10s = N10sManager()

    def update(
        self,
        change_events: List[Dict[str, Any]],
        property_details: Dict[str, List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Run the full ontology update pipeline.

        Args:
            change_events: Schema change events to process.
            property_details: Node labels → property names for new labels.

        Returns:
            Pipeline result dict.
        """
        if not change_events and not property_details:
            return {"success": True, "message": "No changes to process", "updated": False}

        # If no events but we have property_details (force mode), create synthetic events
        if not change_events and property_details:
            change_events = [
                {"type": "label_added", "title": f"New label: {label}", "changes": {"label": label}}
                for label in property_details.keys()
            ]

        result = {
            "success": False,
            "updated": False,
            "steps": {},
        }

        # Step 1: Read current TTL
        current_ttl = self.version_control.get_current()
        result["steps"]["read_current"] = {"chars": len(current_ttl)}

        # Step 2: Generate new TTL
        try:
            new_ttl = self.generator.generate(current_ttl, change_events, property_details)
            result["steps"]["generate"] = {"success": True, "chars": len(new_ttl)}
        except Exception as e:
            logger.error("TTL generation failed: %s", e)
            result["steps"]["generate"] = {"success": False, "error": str(e)}
            return result

        if not new_ttl.strip():
            result["message"] = "LLM returned empty TTL"
            return result

        # Step 3: Validate
        is_valid, error = self.validator.validate(new_ttl)
        result["steps"]["validate"] = {"valid": is_valid, "error": error}

        if not is_valid:
            logger.warning("Generated TTL failed validation: %s", error)
            result["message"] = f"Validation failed: {error}"
            return result

        # Step 4: Save version
        change_summary = "; ".join(e.get("title", "") for e in change_events[:5])
        version_info = self.version_control.save_version(new_ttl, change_summary)
        result["steps"]["version"] = version_info

        # Step 5: Import into Neo4j via n10s
        try:
            # Import the new section with prefixes
            full_import = self.validator.STANDARD_PREFIXES + "\n" + new_ttl
            import_result = self.n10s.import_ttl_inline(full_import)
            result["steps"]["import"] = import_result

            if import_result.get("success"):
                result["success"] = True
                result["updated"] = True
                result["message"] = f"Ontology updated: {version_info.get('version')}"
                logger.info("Ontology update complete: %s", version_info.get("version"))
            else:
                result["message"] = f"n10s import failed: {import_result.get('error')}"
        except Exception as e:
            logger.error("n10s import failed: %s", e)
            result["steps"]["import"] = {"success": False, "error": str(e)}
            result["message"] = f"Import failed: {e}"

        return result
