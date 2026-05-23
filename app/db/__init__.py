"""Database package exports."""

from app.db.base import Base, TimestampUUIDMixin
from app.db.models import Establishment, LeadExport, OfficialMention, Review, Score, Signal


def get_session():
    """Import and return the async session context manager lazily."""

    from app.db.session import get_session as session_get_session

    return session_get_session()

__all__ = [
    "Base",
    "Establishment",
    "LeadExport",
    "OfficialMention",
    "Review",
    "Score",
    "Signal",
    "TimestampUUIDMixin",
    "get_session",
]
