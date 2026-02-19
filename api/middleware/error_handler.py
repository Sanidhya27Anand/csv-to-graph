"""
Error handling middleware for Flask API.
Provides consistent JSON error responses across all endpoints.
"""

import logging
import traceback
from flask import Flask, jsonify, request

logger = logging.getLogger(__name__)


def register_error_handlers(app: Flask) -> None:
    """Register all error handlers with the Flask app."""

    @app.errorhandler(400)
    def bad_request(error):
        return jsonify({
            "success": False,
            "error": "Bad Request",
            "message": str(error.description) if hasattr(error, "description") else str(error),
            "status": 400,
        }), 400

    @app.errorhandler(404)
    def not_found(error):
        return jsonify({
            "success": False,
            "error": "Not Found",
            "message": f"Resource not found: {request.path}",
            "status": 404,
        }), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        return jsonify({
            "success": False,
            "error": "Method Not Allowed",
            "message": f"{request.method} is not allowed on {request.path}",
            "status": 405,
        }), 405

    @app.errorhandler(500)
    def internal_error(error):
        logger.error("Internal server error: %s\n%s", error, traceback.format_exc())
        return jsonify({
            "success": False,
            "error": "Internal Server Error",
            "message": "An unexpected error occurred. Check server logs for details.",
            "status": 500,
        }), 500

    @app.errorhandler(Exception)
    def unhandled_exception(error):
        logger.error("Unhandled exception: %s\n%s", error, traceback.format_exc())
        return jsonify({
            "success": False,
            "error": type(error).__name__,
            "message": str(error),
            "status": 500,
        }), 500
