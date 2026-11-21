from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

HIRING = "hiring_announcement"

# Caps (inroad-docs opportunity-feed.md section 4).
DAILY_CAP = 3
COMPANY_COOLDOWN = timedelta(days=30)
# A new profile is scored against what is still current: the hiring window.
BACKFILL_WINDOW = timedelta(days=45)
MAX_PAGE_SIZE = 200
# Opportunities scored per run, oldest first; a larger backlog carries on
# in the next runs, so one run's work stays bounded.
PENDING_BATCH = 200
# Evidence kept on a match, newest first.
MAX_EVIDENCE = 6


class MatchKind(StrEnum):
    FOLLOWED_COMPANY = "followed_company"  # a company the user saved
    HIRING_FIT = "hiring_fit"  # a hiring post that fits the user's roles


class FeedbackAction(StrEnum):
    SEEN = "seen"
    OPENED = "opened"
    RESEARCHED = "researched"
    DISMISSED = "dismissed"
