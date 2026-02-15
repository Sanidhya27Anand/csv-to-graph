"""
Request logging middleware for Flask API.
Logs all incoming requests and outgoing responses with timing info.
"""

import logging
import time
from flask import Flask, request, g

logger = logging.getLogger(__name__)


def register_request_logging(app: Flask) -> None:
    """Register before/after request hooks for logging."""

    @app.before_request
    def log_request_start():
        g.start_time = time.time()
        logger.info(
            "→ %s %s (from %s)",
            request.method,
            request.path,
            request.remote_addr,
        )

    @app.after_request
    def log_request_end(response):
        elapsed = time.time() - getattr(g, "start_time", time.time())
        logger.info(
            "← %s %s → %d (%.3fs)",
            request.method,
            request.path,
            response.status_code,
            elapsed,
        )
        return response
