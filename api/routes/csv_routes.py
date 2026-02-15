"""
CSV Ingestion API Routes.
Full flow:
  1. Upload CSV → saved to data/sample_csvs/ + analyzed (all rows stored)
  2. Generate schema → LLM returns JSON design → Python builds UNWIND Cypher
  3. Approve → executes Cypher with actual row data as $rows parameter
  4. Auto-triggers pipeline → ontology update → context refresh
"""

import logging
from pathlib import Path

from flask import Blueprint, jsonify, request

from backend.csv_ingestion.csv_analyzer import CSVAnalyzer
from backend.csv_ingestion.schema_generator_llm import SchemaGeneratorLLM
from backend.csv_ingestion.schema_validator import SchemaValidator
from backend.csv_ingestion.neo4j_initializer import Neo4jInitializer
from backend.core.neo4j_client import Neo4jClient

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

csv_bp = Blueprint("csv", __name__)

_workflow_state = {
    "analysis": None,
    "generated": None,
    "validation": None,
    "csv_rows": [],       # ALL rows from CSV for UNWIND
    "saved_files": [],
}


@csv_bp.route("/api/csv/upload", methods=["POST"])
def upload_csv():
    """Upload CSV files — saves to data/sample_csvs/ and analyzes."""
    analyzer = CSVAnalyzer()
    csv_dir = config.PROJECT_ROOT / "data" / "sample_csvs"
    csv_dir.mkdir(parents=True, exist_ok=True)

    try:
        files_data = []
        saved_paths = []

        if request.files:
            for key in request.files:
                file = request.files[key]
                content = file.read().decode("utf-8-sig")
                filename = file.filename or key

                save_path = csv_dir / filename
                save_path.write_text(content, encoding="utf-8")
                saved_paths.append(str(save_path))
                logger.info("CSV saved: %s", save_path)

                files_data.append({"filename": filename, "content": content})

        elif request.is_json:
            body = request.get_json()
            for f in body.get("files", []):
                filename = f.get("filename", "unknown.csv")
                content = f.get("content", "")
                save_path = csv_dir / filename
                save_path.write_text(content, encoding="utf-8")
                saved_paths.append(str(save_path))
                files_data.append({"filename": filename, "content": content})
        else:
            return jsonify({"success": False, "error": "No files provided."}), 400

        if not files_data:
            return jsonify({"success": False, "error": "No files provided"}), 400

        # Analyze (stores ALL rows)
        if len(files_data) == 1:
            analysis = analyzer.analyze_content(files_data[0]["content"], files_data[0]["filename"])
            all_rows = analysis.get("allRows", [])
            analysis_wrapped = {
                "files": [analysis],
                "inferredRelationships": [],
                "totalFiles": 1,
            }
        else:
            analysis_wrapped = analyzer.analyze_multiple(files_data)
            all_rows = []
            for f in analysis_wrapped.get("files", []):
                all_rows.extend(f.get("allRows", []))

        _workflow_state["analysis"] = analysis_wrapped
        _workflow_state["csv_rows"] = all_rows
        _workflow_state["saved_files"] = saved_paths

        # Don't send allRows back to frontend (too large)
        response_analysis = _strip_all_rows(analysis_wrapped)

        return jsonify({
            "success": True,
            "analysis": response_analysis,
            "savedTo": saved_paths,
            "rowCount": len(all_rows),
            "nextStep": "POST /api/csv/generate-schema",
        })

    except Exception as e:
        logger.error("CSV upload failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@csv_bp.route("/api/csv/analyze", methods=["POST"])
def analyze_csv():
    """Analyze CSV content from JSON body."""
    analyzer = CSVAnalyzer()
    try:
        body = request.get_json()
        if not body or "content" not in body:
            return jsonify({"success": False, "error": "Provide 'content'"}), 400

        filename = body.get("filename", "unknown.csv")
        analysis = analyzer.analyze_content(body["content"], filename)
        all_rows = analysis.get("allRows", [])

        _workflow_state["analysis"] = {"files": [analysis], "inferredRelationships": [], "totalFiles": 1}
        _workflow_state["csv_rows"] = all_rows

        response = {k: v for k, v in analysis.items() if k != "allRows"}
        return jsonify({"success": True, "analysis": response})
    except Exception as e:
        logger.error("CSV analysis failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@csv_bp.route("/api/csv/generate-schema", methods=["POST"])
def generate_schema():
    """
    LLM analyzes CSV + existing schema → returns JSON design → Python builds Cypher.
    """
    try:
        body = request.get_json(silent=True) or {}
        analysis = body.get("analysis") or _workflow_state.get("analysis")

        if not analysis:
            return jsonify({"success": False, "error": "Upload a CSV first."}), 400

        generator = SchemaGeneratorLLM()
        generated = generator.generate_schema(analysis)

        # Validate the generated statements
        validator = SchemaValidator()
        validation = validator.validate_all(generated["statements"])

        _workflow_state["generated"] = generated
        _workflow_state["validation"] = validation

        return jsonify({
            "success": True,
            "generated": {
                "rawResponse": generated["rawResponse"],
                "design": generated.get("design", {}),
                "totalStatements": generated["totalStatements"],
                "constraintStatements": len(generated["constraintStatements"]),
                "nodeStatements": len(generated["nodeStatements"]),
                "relationshipStatements": len(generated["relationshipStatements"]),
                "indexStatements": len(generated["indexStatements"]),
                "statements": generated["statements"],  # Show user what will run
            },
            "validation": validation,
            "humanReadableReport": validator.get_human_readable_report(validation),
            "nextStep": "POST /api/csv/create-schema with { 'approved': true }",
        })

    except Exception as e:
        logger.error("Schema generation failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@csv_bp.route("/api/csv/create-schema", methods=["POST"])
def create_schema():
    """
    Execute the generated Cypher (REQUIRES HUMAN APPROVAL).
    UNWIND statements get actual CSV rows as $rows parameter.
    After execution → auto-triggers pipeline for ontology + context update.
    """
    try:
        body = request.get_json()
        if not body:
            return jsonify({"success": False, "error": "JSON body required"}), 400

        if not body.get("approved"):
            return jsonify({"success": False, "error": "Set 'approved': true"}), 403

        dry_run = body.get("dryRun", False)

        generated = _workflow_state.get("generated")
        if not generated:
            return jsonify({"success": False, "error": "Run generate-schema first."}), 400

        statements = generated["statements"]
        csv_rows = _workflow_state.get("csv_rows", [])

        # Execute each statement — UNWIND gets $rows, others run plain
        neo4j = Neo4jClient()
        results = []
        success_count = 0
        error_count = 0

        for i, stmt in enumerate(statements):
            if not stmt.strip():
                continue

            if dry_run:
                results.append({"index": i, "statement": stmt[:200], "status": "skipped"})
                continue

            try:
                if "unwind" in stmt.lower() and "$rows" in stmt:
                    # Pass actual CSV data as $rows parameter
                    logger.info("Executing UNWIND with %d rows: %s", len(csv_rows), stmt[:100])
                    neo4j.run_write(stmt, {"rows": csv_rows})
                else:
                    logger.info("Executing: %s", stmt[:100])
                    neo4j.run_write(stmt)

                results.append({"index": i, "statement": stmt[:200], "status": "success"})
                success_count += 1
            except Exception as e:
                logger.error("Statement %d failed: %s → %s", i, stmt[:80], e)
                results.append({"index": i, "statement": stmt[:200], "status": "error", "error": str(e)})
                error_count += 1

        execution = {
            "totalStatements": len(statements),
            "successCount": success_count,
            "errorCount": error_count,
            "dryRun": dry_run,
            "rowsLoaded": len(csv_rows) if success_count > 0 else 0,
            "results": results,
        }

        # Log event
        from api.routes.frontend_api_routes import add_event
        design = generated.get("design", {})
        label = design.get("nodeLabel", "UNKNOWN")
        add_event(
            event_type="schema_change",
            title=f"CSV Imported: {label}" if not dry_run else "CSV Dry Run",
            description=f"Loaded {len(csv_rows)} rows as :{label} nodes. "
                        f"{success_count}/{len(statements)} statements succeeded.",
            status="success" if error_count == 0 else "warning",
            changes=[
                {"type": "node", "label": label, "action": "created"},
            ] + [
                {"type": "relationship", "label": r.get("type", ""), "action": "created"}
                for r in design.get("relationships", [])
            ],
        )

        # Auto-trigger pipeline to detect new schema → update ontology → refresh context
        pipeline_report = None
        if not dry_run and success_count > 0:
            try:
                from backend.orchestrator.pipeline import Pipeline
                pipeline = Pipeline()
                pipeline_report = pipeline.run(force=True)
                ont_updated = pipeline_report.get("ontologyUpdate", {}).get("updated", False)
                logger.info("Post-CSV pipeline: ontology_updated=%s", ont_updated)
            except Exception as pe:
                logger.warning("Post-CSV pipeline failed (non-fatal): %s", pe)

        return jsonify({
            "success": True,
            "execution": execution,
            "pipelineUpdate": {
                "ran": pipeline_report is not None,
                "hasChanges": pipeline_report.get("hasChanges") if pipeline_report else False,
                "ontologyUpdated": pipeline_report.get("ontologyUpdate", {}).get("updated", False) if pipeline_report else False,
            } if pipeline_report else None,
        })

    except Exception as e:
        logger.error("Schema creation failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


@csv_bp.route("/api/csv/import-data", methods=["POST"])
def import_csv_data():
    """Import CSV data into an existing node type."""
    try:
        body = request.get_json()
        if not body or not body.get("approved"):
            return jsonify({"success": False, "error": "Approval required."}), 403

        content = body.get("content")
        node_label = body.get("nodeLabel")

        if not content or not node_label:
            return jsonify({"success": False, "error": "Provide 'content' and 'nodeLabel'"}), 400

        initializer = Neo4jInitializer()
        result = initializer.import_csv_data(
            csv_content=content,
            node_label=node_label,
            id_column=body.get("idColumn"),
        )

        if result["success"]:
            from api.routes.frontend_api_routes import add_event
            add_event(
                event_type="schema_change",
                title=f"Data Imported: {node_label}",
                description=f"Imported {result['rowsProcessed']} rows as :{node_label}",
                status="success",
            )
            try:
                from backend.orchestrator.pipeline import Pipeline
                Pipeline().run(force=True)
            except Exception as pe:
                logger.warning("Post-import pipeline: %s", pe)

        return jsonify({"success": result["success"], "result": result})
    except Exception as e:
        logger.error("CSV data import failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500


def _strip_all_rows(analysis: dict) -> dict:
    """Remove allRows from analysis before sending to frontend (too large)."""
    import copy
    cleaned = copy.deepcopy(analysis)
    for f in cleaned.get("files", []):
        f.pop("allRows", None)
    return cleaned
