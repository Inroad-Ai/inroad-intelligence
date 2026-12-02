"""Every table, imported in one place so Alembic and the schema test see
the whole metadata."""

from app.core.models import Base
from app.matching.models import Feedback, Match
from app.opportunities.models import FeedCursor, Opportunity
from app.postings.models import Posting
from app.profiles.models import Profile
from app.ratings.models import Rating

__all__ = [
    "Base",
    "FeedCursor",
    "Feedback",
    "Match",
    "Opportunity",
    "Posting",
    "Profile",
    "Rating",
]
