"""
Frontend Routes.
Serves the new simplified frontend:
  /              → CSV Ingestion (main page)
  /dashboard     → Dashboard (schema, TTL versions, synonyms, Neo4j console)
  /query         → Query Generator (natural language to Cypher)
"""

from flask import Blueprint, render_template

frontend_bp = Blueprint(
    "frontend",
    __name__,
    template_folder="../../frontend/templates",
    static_folder="../../frontend/static",
)


# ============================================================================
# MAIN PAGES (New Clean Frontend)
# ============================================================================

@frontend_bp.route("/")
def index():
    """Page 1: CSV Ingestion - main workflow"""
    return render_template("index.html")


@frontend_bp.route("/dashboard")
def dashboard():
    """Page 2: Dashboard - schema monitoring, TTL versions, synonyms"""
    return render_template("dashboard.html")


@frontend_bp.route("/query")
def query_generator():
    """Page 3: Query Generator - natural language to Cypher"""
    return render_template("query.html")


# ============================================================================
# LEGACY ROUTES (Keep for backward compatibility if needed)
# ============================================================================

@frontend_bp.route("/monitor")
def monitor_redirect():
    """Redirect old /monitor to new /dashboard"""
    from flask import redirect
    return redirect("/dashboard")


@frontend_bp.route("/auditor")
def auditor():
    """Auditor page - if you still need this, keep your old template"""
    return render_template("auditor.html")
