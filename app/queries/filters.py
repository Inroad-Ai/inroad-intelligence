"""A catalog query's filters as a search over stored opportunities. Pure.

Different filters are ANDed. One filter may carry several values (a string
or a list); those are alternatives. Filters the feed has no data for are
reported back, never silently dropped."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.matching import fit
from app.queries import constants as c


class FilterError(ValueError):
    """A filter value that cannot be used. Carries the key, never the value."""


_SOURCE = re.compile(r"[a-z0-9_]{1,40}")


@dataclass(frozen=True)
class QuerySpec:
    signal_types: frozenset[str] | None
    # Extra words a signal type needs; a type absent here needs none.
    type_terms: dict[str, tuple[str, ...]]
    days: int
    keyword_groups: tuple[tuple[str, ...], ...]
    countries: frozenset[str]
    region_countries: frozenset[str]
    remote: bool
    threshold: int
    applied: dict[str, str | int | list[str]] = field(default_factory=dict)
    ignored: tuple[str, ...] = ()
    # Register sources; a result must be a domain one of them named.
    sources: frozenset[str] | None = None
    # Visa sponsor registers; a result must be a domain one of them lists.
    visa_registers: frozenset[str] | None = None


def parse(filters: dict[str, str | int | list[str]]) -> QuerySpec:
    signal_types: set[str] = set()
    needs: dict[str, list[tuple[str, ...]]] = {}
    groups: list[tuple[str, ...]] = []
    countries: set[str] = set()
    region: set[str] = set()
    remote = False
    days = c.DEFAULT_DAYS
    threshold = 1
    sources: set[str] = set()
    registers: set[str] = set()
    applied: dict[str, str | int | list[str]] = {}
    ignored: list[str] = []

    for key, value in filters.items():
        if key in c.UNSUPPORTED_FILTERS:
            ignored.append(key)
            continue
        if key in ("signal", "signal_type"):
            for text in _values(key, value):
                alias = c.SIGNAL_ALIASES.get(text)
                kind = alias[0] if alias else text
                signal_types.add(kind)
                needs.setdefault(kind, []).append(alias[1] if alias else ())
        elif key == "keywords":
            groups.append(tuple(v.lower() for v in _values(key, value)))
        elif key == "industry":
            names = [v.lower() for v in _values(key, value)]
            if any(n in c.BROAD_INDUSTRIES for n in names):
                ignored.append(key)
                continue
            groups.append(_union(c.INDUSTRY_TERMS.get(n, (n.replace("_", " "),)) for n in names))
        elif key == "role_keyword":
            names = [v.lower() for v in _values(key, value)]
            groups.append(_union(c.ROLE_TERMS.get(n, (n,)) for n in names))
        elif key == "city":
            groups.append(tuple(v.lower() for v in _values(key, value)))
        elif key == "country":
            for code in (v.upper() for v in _values(key, value)):
                if len(code) != 2 or not code.isalpha():
                    raise FilterError(key)
                countries.add(code)
        elif key == "region":
            for name in (v.upper() for v in _values(key, value)):
                members = c.REGIONS.get(name)
                if members is None:
                    raise FilterError(key)
                region |= members
        elif key == "workplace":
            kinds = {v.lower() for v in _values(key, value)}
            if kinds != {"remote"}:
                ignored.append(key)
                continue
            remote = True
        elif key == "source":
            for name in (v.lower() for v in _values(key, value)):
                if not _SOURCE.fullmatch(name):
                    raise FilterError(key)
                sources.add(name)
        elif key == "visa":
            for name in (v.lower() for v in _values(key, value)):
                if not _SOURCE.fullmatch(name):
                    raise FilterError(key)
                registers.add(name)
        elif key == "days":
            days = _number(key, value, 1, c.MAX_DAYS)
        elif key == "threshold":
            threshold = _number(key, value, 1, 1000)
        else:
            ignored.append(key)
            continue
        applied[key] = value

    # A type that any of its signals leaves unrestricted needs no extra words.
    type_terms = {kind: _union(options) for kind, options in needs.items() if all(options)}
    return QuerySpec(
        signal_types=frozenset(signal_types) or None,
        type_terms=type_terms,
        days=days,
        keyword_groups=tuple(groups),
        countries=frozenset(countries),
        region_countries=frozenset(region),
        remote=remote,
        threshold=threshold,
        applied=applied,
        ignored=tuple(sorted(ignored)),
        sources=frozenset(sources) or None,
        visa_registers=frozenset(registers) or None,
    )


def matches(spec: QuerySpec, signal_type: str, title: str, excerpt: str | None) -> bool:
    """The exact checks the database prefilter cannot do: whole words,
    countries and regions named in the text, remote."""
    text = " ".join(filter(None, (title, excerpt)))
    lower = text.lower()
    extra = spec.type_terms.get(signal_type)
    if extra and not any(_word(term).search(lower) for term in extra):
        return False
    for group in spec.keyword_groups:
        if not any(_word(term).search(lower) for term in group):
            return False
    if spec.remote and not fit.REMOTE.search(text):
        return False
    if spec.countries or spec.region_countries:
        named = fit.named_countries(text)
        if spec.countries and not named & spec.countries:
            return False
        if spec.region_countries and not named & spec.region_countries:
            return False
    return True


def _word(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9+#]){re.escape(term)}(?![a-z0-9+#])")


def _union(options: object) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for terms in options:  # type: ignore[attr-defined]
        for term in terms:
            seen[term] = None
    return tuple(seen)


def _text(key: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > c.MAX_TERM_CHARS:
        raise FilterError(key)
    return value.strip()


def _values(key: str, value: object) -> list[str]:
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list) or not items or len(items) > c.MAX_TERMS:
        raise FilterError(key)
    return [_text(key, item) for item in items]


def _number(key: str, value: object, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise FilterError(key)
    return value
