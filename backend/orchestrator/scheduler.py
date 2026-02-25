"""
Scheduler (Phase 6).
Background task scheduler using APScheduler.
Runs the pipeline at configurable intervals.
"""

import logging
from typing import Optional

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

_scheduler = None


def get_scheduler():
    """Get or create the APScheduler instance."""
    global _scheduler

    if _scheduler is not None:
        return _scheduler

    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.interval import IntervalTrigger

        _scheduler = BackgroundScheduler(
            job_defaults={"coalesce": True, "max_instances": 1}
        )

        # Add the pipeline job
        _scheduler.add_job(
            run_pipeline_job,
            trigger=IntervalTrigger(minutes=config.SCHEMA_POLL_INTERVAL_MINUTES),
            id="schema_pipeline",
            name="Schema Change Detection Pipeline",
            replace_existing=True,
        )

        logger.info(
            "Scheduler created: pipeline runs every %d minutes",
            config.SCHEMA_POLL_INTERVAL_MINUTES,
        )
        return _scheduler

    except ImportError:
        logger.warning("APScheduler not installed. Background scheduling disabled. "
                       "Install with: pip install APScheduler")
        return None


def start_scheduler():
    """Start the background scheduler."""
    scheduler = get_scheduler()
    if scheduler and not scheduler.running:
        scheduler.start()
        logger.info("Scheduler started")
        return True
    return False


def stop_scheduler():
    """Stop the background scheduler."""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
    _scheduler = None


def run_pipeline_job():
    """Job function called by the scheduler."""
    try:
        from backend.orchestrator.pipeline import Pipeline
        pipeline = Pipeline()
        result = pipeline.run()

        if result.get("hasChanges"):
            logger.info("Scheduled pipeline detected changes: %s", result.get("diff", {}).get("summary"))
        else:
            logger.debug("Scheduled pipeline: no changes")

    except Exception as e:
        logger.error("Scheduled pipeline job failed: %s", e)
