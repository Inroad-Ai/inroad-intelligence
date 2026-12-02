"""How a posting's technologies line up with one user's skills. Pure: no
database, no network.

Three outcomes, kept apart on purpose:
- the posting names technologies and some are the user's: matched
- the posting names technologies the user does not list: missing
- the posting names none at all: `stated` is false, and nothing is
  claimed either way. A board that published no text is not a zero.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.postings import skills


@dataclass(frozen=True)
class Relevance:
    matched: tuple[str, ...]
    missing: tuple[str, ...]
    # False when the posting names no technology this vocabulary knows.
    stated: bool

    @property
    def share(self) -> float | None:
        """Of the technologies the posting asks for, the share the user
        has. None when the posting asks for none."""
        wanted = len(self.matched) + len(self.missing)
        if not wanted:
            return None
        return round(len(self.matched) / wanted, 4)


NOT_STATED = Relevance((), (), False)


def relevance(description: str | None, user_skills: Iterable[str]) -> Relevance:
    """For a posting whose technologies have not been worked out yet."""
    return against(skills.mentioned(description), user_skills)


def against(technologies: Iterable[str], user_skills: Iterable[str]) -> Relevance:
    """For a posting whose technologies were stored at ingest."""
    wanted = set(technologies)
    if not wanted:
        return NOT_STATED
    held = known(user_skills)
    return Relevance(
        matched=tuple(sorted(wanted & held)),
        missing=tuple(sorted(wanted - held)),
        stated=True,
    )


def known(user_skills: Iterable[str]) -> set[str]:
    """The user's own skills, as vocabulary names. A skill the vocabulary
    does not know is dropped here: it cannot match a posting's technology
    either way."""
    found = set()
    for skill in user_skills:
        name = skills.canonical(skill)
        if name is not None:
            found.add(name)
    return found
