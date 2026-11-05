from __future__ import annotations

from enum import StrEnum


class Verdict(StrEnum):
    UP = "up"
    DOWN = "down"


class Reason(StrEnum):
    """Why a user passed on a role or company; each teaches one thing."""

    WRONG_STACK = "wrong_stack"
    WRONG_LOCATION = "wrong_location"
    TOO_SENIOR = "too_senior"
    TOO_JUNIOR = "too_junior"
    WRONG_ROLE = "wrong_role"
    NOT_THIS_COMPANY = "not_this_company"


class Level(StrEnum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    STAFF = "staff"


# Below this many ratings agreeing, a pattern is not a preference yet. One
# rating is a reaction to one job; two in the same direction is a pattern.
MIN_EVIDENCE = 2
MAX_RATING_KEY = 512
MAX_SKILLS = 25
# A person rates a few roles a week; this bounds one request, not the habit.
MAX_RATINGS = 2000
