"""
Flask Application Factory.
One server, three apps: Query Generator, Dashboard, Auditor.
"""

import logging
import sys
from pathlib import Path

# Ensure project root is on path
project_root = str(Path(__file__).parent.parent)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import config

from flask import Flask
from flask.logging import default_handler

from api.middleware.error_handler import register_error_handlers
from api.middleware.logger import register_request_logging

from api.routes.health_routes import health_bp
from api.routes.frontend_routes import frontend_bp
from api.routes.frontend_api_routes import frontend_api_bp
from api.routes.csv_routes import csv_bp
from api.routes.query_routes import query_bp
from api.routes.auditor_routes import auditor_bp


logger = logging.getLogger(__name__)


def create_app() -> Flask:
    """Create and configure the Flask application."""

    template_dir = str(Path(__file__).parent.parent / "frontend" / "templates")
    static_dir = str(Path(__file__).parent.parent / "frontend" / "static")

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir,
        static_url_path="/static",
    )

    # ------------------------------------------------------------------ Logging
    log_level = logging.DEBUG if config.FLASK_DEBUG else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(config.LOGS_DIR / "app.log"), mode="a"),
        ],
    )

    # ------------------------------------------------------------------ Middleware
    register_error_handlers(app)
    register_request_logging(app)

    # ------------------------------------------------------------------ CORS
    @app.after_request
    def add_cors_headers(response):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        return response

    # ------------------------------------------------------------------ Blueprints
    app.register_blueprint(health_bp)         # GET /api/health
    app.register_blueprint(frontend_bp)       # All HTML pages: /, /query, /monitor, /auditor, etc.
    app.register_blueprint(frontend_api_bp)   # Dashboard APIs: /api/schema/*, /api/ontology/*, /api/stats, /api/events/*
    app.register_blueprint(csv_bp)            # CSV APIs: /api/csv/*
    app.register_blueprint(query_bp)          # Query Generator APIs: /api/compare, /api/schema, /api/ontology, /api/ttl
    app.register_blueprint(auditor_bp)        # Auditor APIs: /api/rules/*, /api/violations/*

    logger.info("Registered blueprints: health, frontend, frontend_api, csv, query, auditor")

    # Ensure storage directories exist
    for d in [config.SCHEMA_SNAPSHOTS_DIR, config.CONTEXT_CACHE_DIR,
              config.AUDIT_LOGS_DIR, config.LOGS_DIR,
              config.STORAGE_DIR / "ttl_history",
              config.PROJECT_ROOT / "data" / "sample_csvs"]:
        d.mkdir(parents=True, exist_ok=True)

    # Fix TTL file permissions (zip extraction can make it read-only)
    try:
        import os
        ttl = config.TTL_FILE_PATH
        if ttl.exists() and not os.access(str(ttl), os.W_OK):
            os.chmod(str(ttl), 0o644)
            logger.info("Fixed TTL file permissions: %s", ttl)
    except Exception as e:
        logger.warning("Could not fix TTL permissions: %s", e)

    # Start background scheduler (optional — runs pipeline every N minutes)
    try:
        from backend.orchestrator.scheduler import start_scheduler
        start_scheduler()
        logger.info("Background scheduler started (every %d min)", config.SCHEMA_POLL_INTERVAL_MINUTES)
    except Exception as e:
        logger.warning("Scheduler not started: %s (install APScheduler to enable)", e)

    return app


# ============================================================================
# Entry point
# ============================================================================

if __name__ == "__main__":
    app = create_app()

    logger.info("=" * 60)
    logger.info("Starting Healthcare Intelligence Platform")
    logger.info("=" * 60)
    logger.info("Query Generator:  http://%s:%s/query", config.FLASK_HOST, config.FLASK_PORT)
    logger.info("Dashboard:        http://%s:%s/monitor", config.FLASK_HOST, config.FLASK_PORT)
    logger.info("Billing Auditor:  http://%s:%s/auditor", config.FLASK_HOST, config.FLASK_PORT)
    logger.info("Health Check:     http://%s:%s/api/health", config.FLASK_HOST, config.FLASK_PORT)
    logger.info("=" * 60)

    app.run(
        host=config.FLASK_HOST,
        port=config.FLASK_PORT,
        debug=config.FLASK_DEBUG,
    )
