"""
Context Cache (Phase 4).
In-memory cache for LLM context with TTL-based invalidation.
Can be swapped for Redis in production.
"""

import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class ContextCache:
    """In-memory context cache with disk persistence."""

    def __init__(self, ttl_seconds: int = 300):
        self._cache: Optional[Dict[str, Any]] = None
        self._timestamp: float = 0
        self._ttl = ttl_seconds
        self._cache_file = config.CONTEXT_CACHE_DIR / "context_cache.json"
        config.CONTEXT_CACHE_DIR.mkdir(parents=True, exist_ok=True)

        # Try loading from disk on startup
        self._load_from_disk()

    def get(self) -> Optional[Dict[str, Any]]:
        """Get cached context if not expired."""
        if self._cache is None:
            return None

        if time.time() - self._timestamp > self._ttl:
            logger.info("Context cache expired (age: %.0fs, TTL: %ds)",
                        time.time() - self._timestamp, self._ttl)
            return None

        logger.debug("Context cache hit (age: %.0fs)", time.time() - self._timestamp)
        return self._cache

    def set(self, context: Dict[str, Any]) -> None:
        """Store context in cache."""
        self._cache = context
        self._timestamp = time.time()
        self._save_to_disk()
        logger.info("Context cached (%d keys)", len(context))

    def invalidate(self) -> None:
        """Force cache invalidation."""
        self._cache = None
        self._timestamp = 0
        logger.info("Context cache invalidated")

    def is_valid(self) -> bool:
        """Check if cache has a valid (non-expired) entry."""
        return self._cache is not None and (time.time() - self._timestamp) <= self._ttl

    def get_status(self) -> Dict[str, Any]:
        """Get cache status info."""
        age = time.time() - self._timestamp if self._timestamp > 0 else -1
        return {
            "cached": self._cache is not None,
            "valid": self.is_valid(),
            "ageSeconds": round(age, 1) if age >= 0 else None,
            "ttlSeconds": self._ttl,
        }

    def _save_to_disk(self) -> None:
        """Persist cache to disk."""
        try:
            data = {
                "timestamp": self._timestamp,
                "context": self._cache,
            }
            self._cache_file.write_text(json.dumps(data, default=str))
        except Exception as e:
            logger.warning("Failed to save context cache: %s", e)

    def _load_from_disk(self) -> None:
        """Load cache from disk if available and not expired."""
        try:
            if self._cache_file.exists():
                data = json.loads(self._cache_file.read_text())
                ts = data.get("timestamp", 0)
                if time.time() - ts <= self._ttl:
                    self._cache = data.get("context")
                    self._timestamp = ts
                    logger.info("Loaded context cache from disk (age: %.0fs)", time.time() - ts)
        except Exception as e:
            logger.warning("Failed to load context cache from disk: %s", e)
