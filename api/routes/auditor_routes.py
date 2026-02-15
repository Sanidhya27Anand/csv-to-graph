"""
Auditor API Routes.
Endpoints for the AI Billing Auditor page.
Handles rule creation, violation checking, rule management.
"""

import logging
from flask import Blueprint, jsonify, request

from backend.query_generation.rule_interpreter import RuleInterpreter

logger = logging.getLogger(__name__)

auditor_bp = Blueprint("auditor", __name__)

# Singleton interpreter (reused across requests)
_interpreter = None


def _get_interpreter():
    global _interpreter
    if _interpreter is None:
        _interpreter = RuleInterpreter()
    return _interpreter


@auditor_bp.route("/api/rules/preview", methods=["POST"])
def preview_rule():
    """Preview a rule — interpret without creating."""
    body = request.get_json()
    rule_text = body.get("rule_text", "")

    if not rule_text:
        return jsonify({"success": False, "error": "No rule_text provided"}), 400

    interpreter = _get_interpreter()
    result = interpreter.preview_rule(rule_text)
    return jsonify(result)


@auditor_bp.route("/api/rules", methods=["GET"])
def list_rules():
    """Get all rules."""
    interpreter = _get_interpreter()
    rules = interpreter.get_all_rules()
    return jsonify({"success": True, "rules": rules})


@auditor_bp.route("/api/rules", methods=["POST"])
def create_rule():
    """Create a new rule."""
    body = request.get_json()
    rule_text = body.get("rule_text", "")
    created_by = body.get("created_by", "user")

    if not rule_text:
        return jsonify({"success": False, "error": "No rule_text provided"}), 400

    interpreter = _get_interpreter()
    result = interpreter.create_rule(rule_text, created_by)
    return jsonify(result)


@auditor_bp.route("/api/rules/<rule_id>/check", methods=["POST"])
def check_violations(rule_id):
    """Run violation check for a specific rule."""
    interpreter = _get_interpreter()
    result = interpreter.check_violations(rule_id)
    return jsonify(result)


@auditor_bp.route("/api/rules/<rule_id>/toggle", methods=["PUT"])
def toggle_rule(rule_id):
    """Toggle a rule active/inactive."""
    body = request.get_json()
    active = body.get("active", True)

    interpreter = _get_interpreter()
    result = interpreter.toggle_rule(rule_id, active)
    return jsonify(result)


@auditor_bp.route("/api/rules/<rule_id>", methods=["DELETE"])
def delete_rule(rule_id):
    """Delete a rule."""
    interpreter = _get_interpreter()
    result = interpreter.delete_rule(rule_id)
    return jsonify(result)


@auditor_bp.route("/api/violations/summary", methods=["GET"])
def violations_summary():
    """Get summary stats for the auditor dashboard."""
    interpreter = _get_interpreter()
    result = interpreter.get_violations_summary()
    return jsonify(result)
