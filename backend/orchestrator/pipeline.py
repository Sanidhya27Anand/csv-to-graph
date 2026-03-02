"""
Pipeline Orchestrator (Phase 6).
Chains the full pipeline: Schema Detection → Ontology Update → Context Refresh.
"""

import logging
from typing import Any, Dict

from backend.schema_manager.schema_detector import SchemaDetector
from backend.schema_manager.schema_differ import SchemaDiffer
from backend.schema_manager.schema_versioning import SchemaVersioning
from backend.schema_manager.change_events import ChangeEventGenerator
from backend.ontology_manager.ontology_updater import OntologyUpdater
from backend.context_manager.context_builder import ContextBuilder
from backend.context_manager.context_cache import ContextCache
from backend.context_manager.context_versioning import ContextVersioning

logger = logging.getLogger(__name__)


class Pipeline:
    """Orchestrates the full schema → ontology → context pipeline."""

    def __init__(self):
        self.detector = SchemaDetector()
        self.differ = SchemaDiffer()
        self.versioning = SchemaVersioning()
        self.event_generator = ChangeEventGenerator()
        self.ontology_updater = OntologyUpdater()
        self.context_builder = ContextBuilder()
        self.context_cache = ContextCache()
        self.context_versioning = ContextVersioning()

    def run(self, force: bool = False) -> Dict[str, Any]:
        """
        Run the full pipeline.

        Args:
            force: If True, skip diff and always update.

        Returns:
            Pipeline execution report.
        """
        report = {
            "schemaDetection": None,
            "diff": None,
            "events": [],
            "ontologyUpdate": None,
            "contextRefresh": None,
            "hasChanges": False,
        }

        try:
            # 1. Detect current schema
            logger.info("Pipeline: Step 1 — Detecting schema...")
            current_snapshot = self.detector.detect()

            # 2. Compare with previous
            previous = self.versioning.get_latest()
            if previous and not force:
                prev_snapshot = previous.get("snapshot", {})
                diff = self.differ.diff(prev_snapshot, current_snapshot)
            else:
                # First run or forced — treat everything as new
                diff = {
                    "hasChanges": True,
                    "addedLabels": current_snapshot.get("labels", []),
                    "removedLabels": [],
                    "addedRelationships": [],
                    "removedRelationships": [],
                    "propertyChanges": [],
                    "summary": "Initial detection or forced sync",
                }

            report["diff"] = diff

            # 3. Save new snapshot
            version = self.versioning.save_snapshot(current_snapshot)
            report["schemaDetection"] = {
                "version": version,
                "totalLabels": current_snapshot.get("totalLabels", 0),
                "totalNodes": current_snapshot.get("totalNodes", 0),
            }

            if not diff.get("hasChanges") and not force:
                report["hasChanges"] = False
                logger.info("Pipeline: No changes detected. Skipping ontology/context update.")
                return report

            report["hasChanges"] = True

            # 4. Generate change events
            logger.info("Pipeline: Step 4 — Generating change events...")
            events = self.event_generator.generate_events(diff, version)
            report["events"] = events

            # Log events to dashboard
            try:
                from api.routes.frontend_api_routes import add_event
                for evt in events:
                    add_event(
                        event_type=evt.get("type", "schema"),
                        title=evt.get("title", "Schema Change"),
                        description=evt.get("description", ""),
                        status=evt.get("status", "detected"),
                        changes=evt.get("changes", []),
                    )
            except Exception as e:
                logger.warning("Could not log events to dashboard: %s", e)

            # 5. Update ontology
            should_update_ontology = diff.get("addedLabels") or force
            if should_update_ontology:
                logger.info("Pipeline: Step 5 — Updating ontology...")
                # Get property details for new/all labels
                target_labels = diff.get("addedLabels") or current_snapshot.get("labels", [])
                property_details = {}
                for label in target_labels:
                    nd = current_snapshot.get("nodeDetails", {}).get(label, {})
                    property_details[label] = nd.get("properties", [])

                ontology_result = self.ontology_updater.update(events or [], property_details)
                report["ontologyUpdate"] = ontology_result

                # Reload TTL resolver so new synonyms are available immediately
                if ontology_result.get("updated"):
                    try:
                        from backend.core.ttl_resolver import TTLResolver
                        resolver = TTLResolver()
                        resolver.reload()
                        logger.info("Pipeline: TTL resolver reloaded with new synonyms")
                    except Exception as re_err:
                        logger.warning("TTL resolver reload failed: %s", re_err)
            else:
                report["ontologyUpdate"] = {"message": "No new labels — ontology update skipped"}

            # 6. Refresh context
            logger.info("Pipeline: Step 6 — Refreshing context...")
            context = self.context_builder.build()
            self.context_cache.set(context)
            self.context_versioning.save(context)
            report["contextRefresh"] = {
                "version": context.get("schemaVersion"),
                "totalTokens": context.get("tokenEstimate", {}).get("total", 0),
                "buildTime": context.get("metadata", {}).get("buildTime", 0),
            }

            logger.info("Pipeline complete: %s", "changes processed" if report["hasChanges"] else "no changes")
            return report

        except Exception as e:
            logger.error("Pipeline failed: %s", e)
            report["error"] = str(e)
            return report
