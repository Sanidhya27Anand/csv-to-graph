"""
Event Queue (Phase 6).
Simple in-memory event queue for pipeline coordination.
Events flow: schema changes → ontology updates → context refreshes.
"""

import logging
import threading
from collections import deque
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class EventQueue:
    """Thread-safe in-memory event queue."""

    def __init__(self, max_size: int = 1000):
        self._queue: deque = deque(maxlen=max_size)
        self._lock = threading.Lock()
        self._subscribers: List = []

    def push(self, event: Dict[str, Any]) -> None:
        """Add an event to the queue."""
        with self._lock:
            self._queue.append(event)
            logger.debug("Event queued: %s", event.get("type", "unknown"))

        # Notify subscribers
        for callback in self._subscribers:
            try:
                callback(event)
            except Exception as e:
                logger.warning("Subscriber callback failed: %s", e)

    def pop(self) -> Optional[Dict[str, Any]]:
        """Get and remove the oldest event."""
        with self._lock:
            if self._queue:
                return self._queue.popleft()
            return None

    def peek(self, count: int = 10) -> List[Dict[str, Any]]:
        """View events without removing them."""
        with self._lock:
            return list(self._queue)[-count:]

    def size(self) -> int:
        """Get queue size."""
        return len(self._queue)

    def subscribe(self, callback) -> None:
        """Register a callback for new events."""
        self._subscribers.append(callback)

    def clear(self) -> None:
        """Clear all events."""
        with self._lock:
            self._queue.clear()


# Global singleton
event_queue = EventQueue()
