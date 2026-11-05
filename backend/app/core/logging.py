"""Structured logging configuration with context variables.

Tracks job_id, business_id, and inspection_id across async boundaries.
OWNER: Muhammad Ali (Database & Auth)
"""

import contextvars
import logging
import sys
import structlog
from app.core.config import settings

# Context variables for structured correlation
job_id_var = contextvars.ContextVar("job_id", default=None)
business_id_var = contextvars.ContextVar("business_id", default=None)
inspection_id_var = contextvars.ContextVar("inspection_id", default=None)


def add_correlation_ids(logger, log_method, event_dict):
    """Add active correlation IDs to the log event."""
    job_id = job_id_var.get()
    business_id = business_id_var.get()
    inspection_id = inspection_id_var.get()

    if job_id:
        event_dict["job_id"] = job_id
    if business_id:
        event_dict["business_id"] = business_id
    if inspection_id:
        event_dict["inspection_id"] = inspection_id

    return event_dict


def setup_logging():
    """Configure structlog."""
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            add_correlation_ids,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer() if settings.ENVIRONMENT == "production" else structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


logger = structlog.get_logger()
