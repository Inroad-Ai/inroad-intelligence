"""The rules a hiring post must pass before it is scored: the role's family
and stack, its level for the years worked, and whether the person can work
where it is. Pure. The same rules as inroad-api's services/match_fit.py,
read from a post's first line instead of a structured posting; change both
together."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.matching.countries import countries_in, country_code, country_name


def _codes(codes: str) -> frozenset[str]:
    return frozenset(codes.split())


_EUROPE = _codes(
    "AL AD AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT MD MC ME NL "
    "MK NO PL PT RO SM RS SK SI ES SE CH UA GB VA XK"
)
_MIDDLE_EAST = _codes("AE SA QA KW BH OM JO LB IL IQ IR SY YE PS EG TR")
_AFRICA = _codes(
    "DZ AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY "
    "MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW"
)
_APAC = _codes(
    "PK IN BD LK NP BT MV AF CN HK MO TW JP KR KP MN SG MY ID PH VN TH KH LA MM BN TL AU NZ PG FJ"
)
_LATAM = _codes("MX GT BZ HN SV NI CR PA CU DO HT JM PR CO VE EC PE BO PY UY AR CL BR")
_NORTH_AMERICA = frozenset({"US", "CA"})
_EVERYWHERE = re.compile(r"\b(worldwide|anywhere|global|globally|international)\b", re.I)
# Before countries: "Latin America" must not read as "America".
_REGIONS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = (
    (re.compile(r"\bemea\b", re.I), _EUROPE | _MIDDLE_EAST | _AFRICA),
    (re.compile(r"\b(europe|european union|eu)\b", re.I), _EUROPE),
    (re.compile(r"\b(middle east|mena|gcc|gulf)\b", re.I), _MIDDLE_EAST),
    (re.compile(r"\b(apac|asia[- ]pacific|asia|south asia)\b", re.I), _APAC),
    (re.compile(r"\b(latam|latin america|south america|central america)\b", re.I), _LATAM),
    (re.compile(r"\b(north america|americas)\b", re.I), _NORTH_AMERICA | _LATAM),
)
# Not "distributed": "Distributed Systems Engineer" is a role, not a place.
REMOTE = re.compile(r"\bremote\b|work from home|\bwfh\b", re.I)
# Where a hiring post's first line changes subject: "Acme | Role | REMOTE (US)".
_SEGMENTS = re.compile(r"\s*(?:\||;|•|\s[-–—]\s)\s*")
_VISA = re.compile(r"\bvisa\b|\bsponsor(ship)?\b|\brelocation\b", re.I)
_NO_VISA = re.compile(
    r"\bno (visa|sponsorship|relocation)|\b(not|unable to|cannot|can't|won't) (\w+ )?sponsor|"
    r"without sponsorship|must (already )?(be authori[sz]ed|have the right)",
    re.I,
)
# "Product Engineer (Product Manager role, not a Full-stack role)" is not full stack.
_NEGATED = re.compile(r"\bnot (?:a |an |the )?[^|,;()]*?\brole\b|\(not [^)]*\)", re.I)
# "Full Time" is not half of "Full Stack Engineer".
_EMPLOYMENT = re.compile(r"\b(full|part)[- ]?time\b", re.I)

_JUNIOR = re.compile(r"\b(junior|jr\.?|intern|internship|graduate|entry[- ]level|trainee)\b", re.I)
_SENIOR = re.compile(r"\b(senior|sr\.?|lead)\b", re.I)
_STAFF = re.compile(r"\b(staff|principal|head of|director|vp|vice president|chief)\b", re.I)

_FAMILIES: dict[str, re.Pattern[str]] = {
    "frontend": re.compile(r"front[- ]?end|\breact\b|\bui engineer\b|\bweb developer\b", re.I),
    "backend": re.compile(r"back[- ]?end|\bserver[- ]side\b|\bapi engineer\b", re.I),
    "fullstack": re.compile(r"full[- ]?stack", re.I),
    "mobile": re.compile(r"\bmobile\b|\bios\b|\bandroid\b|\bflutter\b|react native", re.I),
    "data_analysis": re.compile(
        r"\bdata analyst|\banalytics\b|business intelligence|\bbi\b|product analyst", re.I
    ),
    "data_engineering": re.compile(r"data engineer|analytics engineer|\betl\b", re.I),
    "ml": re.compile(
        r"machine learning|\bml\b|mlops|\bai engineer|data scientist|deep learning|\bnlp\b", re.I
    ),
    "devops": re.compile(
        r"devops|\bsre\b|site reliability|platform engineer|infrastructure|cloud engineer", re.I
    ),
    "qa": re.compile(r"\bqa\b|quality assurance|test engineer|\bsdet\b|automation tester", re.I),
    "security": re.compile(r"security|penetration|\bsoc\b", re.I),
    "embedded": re.compile(r"embedded|firmware|hardware|\bfpga\b", re.I),
    "design": re.compile(r"designer|\bux\b|ui/ux", re.I),
    "product": re.compile(r"product manager|product owner", re.I),
    "sales": re.compile(r"\bsales\b|account executive|business development", re.I),
    "sales_engineering": re.compile(
        r"\bsolutions? (engineer|architect|consultant)|\bsales engineer|pre-?sales", re.I
    ),
    "support": re.compile(
        r"\bsupport (engineer|specialist|analyst|agent)|technical support|it support|"
        r"customer (support|success)|help ?desk|service desk",
        re.I,
    ),
}
_STACK = re.compile(
    r"(?<![\w.+#])(php|laravel|java|kotlin|scala|\.net|c#|ruby|rails|golang|go|python|"
    r"django|node\.?js|react|angular|vue|swift|flutter|salesforce|sap|wordpress|magento|"
    r"c\+\+|rust|elixir)(?![\w+#])",
    re.I,
)
_COMPATIBLE = {
    "fullstack": {"frontend", "backend"},
    "frontend": {"fullstack"},
    "backend": {"fullstack"},
}
_GENERIC_SOFTWARE = {"frontend", "backend", "fullstack", "data_engineering", "devops"}
_GENERIC_TARGET_TAKES = {"frontend", "backend", "fullstack"}
_MANAGES = re.compile(
    r"\b(engineering|software|development|data|design|team)\s+manager\b|\bmanager,", re.I
)
_HEADS = re.compile(
    r"\b(engineer|developer|analyst|scientist|designer|manager|architect|programmer)\b", re.I
)
_UNSTATED_REGION_WEIGHT = 0.5


@dataclass(frozen=True)
class Place:
    reason: str
    # How sure the post is open to the person: 1, or half for a bare "Remote".
    weight: float


def role_text(title: str) -> str:
    """The first line without negated roles or employment type."""
    return _EMPLOYMENT.sub(" ", _NEGATED.sub(" ", title))


def role_ok(title: str, target_roles: tuple[str, ...], skills: tuple[str, ...]) -> bool:
    """A title naming another family ("Android"), or a stack none of the
    person's skills cover ("PHP"), is a different job however many words it
    shares with a target role. Several roles in one post: any one may fit."""
    # Managing people is a different job from doing the work; same rule as
    # inroad-api's match_fit.
    if _MANAGES.search(title) and not any(_MANAGES.search(role) for role in target_roles):
        return False
    stack = {match.lower() for match in _STACK.findall(title)}
    known = " ".join(skills).lower()
    if (
        stack
        and known
        and not any(re.search(rf"(?<![\w+#.]){re.escape(s)}(?![\w+#])", known) for s in stack)
    ):
        return False
    title_families = _families(title)
    target_families: set[str] = set()
    generic_target = False
    for role in target_roles:
        families = _families(role)
        target_families |= families
        generic_target = generic_target or (not families and bool(_HEADS.search(role)))
    allowed = set(target_families)
    for family in target_families:
        allowed |= _COMPATIBLE.get(family, set())
    if generic_target:
        allowed |= _GENERIC_TARGET_TAKES
    if title_families:
        return not allowed or bool(title_families & allowed)
    # A title with no specialty fits a generic or general software target only.
    return not target_families or generic_target or bool(target_families & _GENERIC_SOFTWARE)


def level_ok(title: str, years: float | None) -> bool:
    """Staff and principal roles need 7 years; senior 3; junior roles are
    for under 3. Unknown years rule out only staff-level roles. A post
    hiring at several levels ("Senior, Staff") fits when one of them does."""
    levels = [
        ok
        for pattern, ok in (
            (_STAFF, years is not None and years >= 7),
            (_SENIOR, years is None or years >= 3),
            (_JUNIOR, years is None or years < 3),
        )
        if pattern.search(title)
    ]
    return not levels or any(levels)


def place(
    title: str,
    text: str,
    location: str | None,
    preferences: frozenset[str],
    excluded: frozenset[str] = frozenset(),
) -> Place | None:
    """Why the person can work this job, or None. Read from the first line,
    where hiring posts say where: "REMOTE (US)" is not open to Pakistan, and
    a bare "REMOTE" is kept at half weight since it may be. A post naming
    only places the person left out never fits."""
    if excluded and (named := _named(title)) and named <= excluded:
        return None
    if not preferences:
        return Place("", 0.0)
    home = country_code(location or "")
    if "remote" in preferences:
        remote = " ".join(s for s in _SEGMENTS.split(title) if REMOTE.search(s))
        if remote:
            open_here = _remote_open_to(remote, home)
            if open_here is not None:
                return open_here
    if preferences & {"onsite", "hybrid"} and home and home in countries_in(title):
        city = (location or "").split(",")[0].strip()
        return Place(f"In {city or country_name(home)}", 1.0)
    if "relocation" in preferences and _VISA.search(text) and not _NO_VISA.search(text):
        return Place("Mentions visa or relocation", 1.0)
    return None


def _named(text: str) -> set[str]:
    """Countries a text names, directly or through a region."""
    regions: set[str] = set()
    for pattern, members in _REGIONS:
        if pattern.search(text):
            regions |= members
            text = pattern.sub(" ", text)
    return regions | countries_in(text)


def _remote_open_to(text: str, home: str | None) -> Place | None:
    if _EVERYWHERE.search(text):
        return Place("Remote, open anywhere", 1.0)
    named = _named(text)
    if not named:
        return Place("Remote, region not stated", _UNSTATED_REGION_WEIGHT)
    if home and home in named:
        return Place(f"Remote, open to {country_name(home)}", 1.0)
    return None


def families(text: str) -> set[str]:
    """The role families a title names (for the query results)."""
    return _families(text)


def named_countries(text: str) -> set[str]:
    """Countries a text names, directly or through a region."""
    return _named(text)


def _families(text: str) -> set[str]:
    return {name for name, pattern in _FAMILIES.items() if pattern.search(text)}
