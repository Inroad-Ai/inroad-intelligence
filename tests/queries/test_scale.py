"""POST /v1/query-results at scale: ~2500 synthetic opportunities with known
ground truth, many filter combinations, many engineer profiles. The expected
answer is computed from the generator's attributes, never from the code under
test."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.matching import fit
from tests.support.factories import opportunity, opted_in, store
from tests.support.service_tokens import bearer


def _down(key: str, **fields) -> dict:
    return {
        "rating_key": key,
        "verdict": "down",
        "reasons": ["wrong_stack"],
        "domain": f"{key}.com",
        "rated_at": "2026-11-05T10:00:00Z",
        **fields,
    }


HIRING, FUNDING, LAUNCH, EXPANSION = (
    "hiring_announcement",
    "funding",
    "product_launch",
    "expansion",
)
EU = {"DE", "NL", "IE", "FR", "SE"}
STACKS = {
    "java": ["Java", "Spring"],
    "javascript": ["JavaScript", "Node.js"],
    "typescript": ["TypeScript", "React"],
    "python": ["Python", "Django"],
    "go": ["Go"],
    "rust": ["Rust"],
    "csharp": ["C#", ".NET"],
    "kotlin": ["Kotlin"],
    "php": ["PHP", "Laravel"],
    "ruby": ["Ruby", "Rails"],
    "cpp": ["C++"],
    "swift": ["Swift"],
}
ROLES = {
    "backend": "Backend Engineer",
    "frontend": "Frontend Engineer",
    "fullstack": "Full Stack Engineer",
    "devops": "DevOps Engineer",
    "ml": "Machine Learning Engineer",
    "data": "Data Engineer",
    "mobile": "Mobile Engineer",
    "qa": "QA Engineer",
    "security": "Security Engineer",
    "founding": "Founding Engineer",
    "designer": "Product Designer",
    "sales": "Account Executive",
}
ROLE_WEIGHTS = [10, 7, 6, 4, 3, 3, 3, 2, 2, 2, 2, 2]
# (text, country, remote, city)
PLACES = [
    ("Remote", None, True, None),
    ("London UK", "GB", False, "london"),
    ("Berlin Germany", "DE", False, "berlin"),
    ("Amsterdam Netherlands", "NL", False, "amsterdam"),
    ("Dublin Ireland", "IE", False, "dublin"),
    ("Paris France", "FR", False, "paris"),
    ("Stockholm Sweden", "SE", False, "stockholm"),
    ("New York USA", "US", False, "new york"),
    ("Toronto Canada", "CA", False, "toronto"),
    ("Bangalore India", "IN", False, "bangalore"),
    ("Remote Germany", "DE", True, None),
    ("", None, False, None),
]
INDUSTRY_PHRASES = {
    "ai": "artificial intelligence tooling",
    "fintech": "payments",
    "climate_tech": "clean energy software",
    "healthtech": "clinical software",
    "cybersecurity": "cybersecurity platform",
}
LEVELS = ["", "", "Junior", "Senior", "Staff"]


@dataclass(frozen=True)
class Gen:
    signal_id: object
    domain: str
    kind: str
    title: str
    age: int
    current: bool
    stack: str | None = None
    words: frozenset[str] = frozenset()
    role: str | None = None
    level: str = ""
    country: str | None = None
    remote: bool = False
    city: str | None = None
    tags: frozenset[str] = frozenset()


def generate(n: int = 2500, seed: int = 7) -> tuple[list[Gen], list[dict]]:
    rng = random.Random(seed)
    now = datetime.now(UTC)
    domains = [f"co{i}.example" for i in range(600)]
    gens: list[Gen] = []
    rows: list[dict] = []
    for _ in range(n):
        # A few companies post a lot.
        domain = domains[min(int(rng.expovariate(1 / 150)), len(domains) - 1)]
        company = domain.split(".")[0].capitalize()
        age = rng.randint(0, 60)
        current = rng.random() > 0.05
        kind = rng.choices([HIRING, FUNDING, LAUNCH, EXPANSION], [75, 15, 6, 4])[0]
        excerpt = None
        fields: dict = {}
        if kind == HIRING:
            stack = rng.choice(list(STACKS))
            role = rng.choices(list(ROLES), ROLE_WEIGHTS)[0]
            level = rng.choice(LEVELS)
            text, country, remote, city = rng.choice(PLACES)
            tokens = STACKS[stack]
            head = " ".join(filter(None, (level, ROLES[role], *tokens)))
            title = " | ".join(filter(None, (company, head, text)))
            tags = {"ai"} if role == "ml" else {"cybersecurity"} if role == "security" else set()
            if rng.random() < 0.35:
                industry = rng.choice(list(INDUSTRY_PHRASES))
                excerpt = f"{company} builds {INDUSTRY_PHRASES[industry]}."
                tags.add(industry)
            fields = dict(
                stack=stack,
                words=frozenset(t.lower() for t in tokens),
                role=role,
                level=level,
                country=country,
                remote=remote,
                city=city,
                tags=frozenset(tags),
            )
        elif kind == FUNDING:
            industry = rng.choice(list(INDUSTRY_PHRASES))
            title = f"{company} raises ${rng.randint(1, 80)}M for {INDUSTRY_PHRASES[industry]}"
            fields = dict(tags=frozenset({industry}))
        elif kind == LAUNCH:
            title = f"{company} launches a new product"
        else:
            title = f"{company} expands its team"
        row = opportunity(
            title,
            domain=domain,
            signal_type=kind,
            is_current=current,
            observed_at=now - timedelta(days=age, hours=12),
            excerpt=excerpt,
        )
        rows.append(row)
        gens.append(Gen(row["signal_id"], domain, kind, title, age, current, **fields))
    return gens, rows


def test_ground_truth_places_are_what_the_matcher_reads():
    for text, country, remote, _ in PLACES:
        assert fit.named_countries(text) == ({country} if country else set()), text
        assert bool(fit.REMOTE.search(text)) == remote, text


def _in(values):
    return lambda g: g.country in values


# key -> (filter value, predicate over Gen, ignored?)
COMPONENTS: dict[str, list[Any]] = {
    "signal": [
        ("open_jobs", lambda g: g.kind == HIRING, False),
        ("funding_recent", lambda g: g.kind == FUNDING, False),
        (["funding_recent", "open_jobs"], lambda g: g.kind in (FUNDING, HIRING), False),
        ("first_engineer", lambda g: g.kind == HIRING and g.role == "founding", False),
        (
            ["first_engineer", "funding_recent"],
            lambda g: (g.kind == HIRING and g.role == "founding") or g.kind == FUNDING,
            False,
        ),
        (["first_engineer", "open_jobs"], lambda g: g.kind == HIRING, False),
        ("product_launch", lambda g: g.kind == LAUNCH, False),
        (["open_jobs", "product_launch", "expansion"], lambda g: g.kind != FUNDING, False),
    ],
    "keywords": [
        (["java"], lambda g: "java" in g.words, False),
        (["javascript"], lambda g: "javascript" in g.words, False),
        (["typescript"], lambda g: "typescript" in g.words, False),
        (
            ["java", "javascript", "typescript"],
            lambda g: bool(g.words & {"java", "javascript", "typescript"}),
            False,
        ),
        (["node.js"], lambda g: "node.js" in g.words, False),
        (["c++"], lambda g: "c++" in g.words, False),
        (["c#"], lambda g: "c#" in g.words, False),
        (["go"], lambda g: "go" in g.words, False),
        (["react", "kotlin"], lambda g: bool(g.words & {"react", "kotlin"}), False),
        ("python", lambda g: "python" in g.words, False),
    ],
    "industry": [
        (["ai"], lambda g: "ai" in g.tags, False),
        ("fintech", lambda g: "fintech" in g.tags, False),
        (["ai", "fintech"], lambda g: bool(g.tags & {"ai", "fintech"}), False),
        (
            ["climate_tech", "healthtech"],
            lambda g: bool(g.tags & {"climate_tech", "healthtech"}),
            False,
        ),
        ("cybersecurity", lambda g: "cybersecurity" in g.tags, False),
        (["software", "ai"], lambda g: True, True),
    ],
    "role_keyword": [
        ("backend", lambda g: g.role == "backend", False),
        (["backend", "frontend"], lambda g: g.role in ("backend", "frontend"), False),
        ("machine learning", lambda g: g.role == "ml", False),
        ("devops", lambda g: g.role == "devops", False),
        ("product design", lambda g: g.role == "designer", False),
        (
            "engineer",
            lambda g: g.role is not None and g.role not in ("designer", "sales"),
            False,
        ),
    ],
    "country": [
        ("GB", _in({"GB"}), False),
        ("gb", _in({"GB"}), False),
        (["GB", "IE"], _in({"GB", "IE"}), False),
        (["DE", "NL", "FR"], _in({"DE", "NL", "FR"}), False),
        ("US", _in({"US"}), False),
        (["CA", "IN"], _in({"CA", "IN"}), False),
    ],
    "region": [("EU", lambda g: g.country in EU, False)],
    "workplace": [
        ("remote", lambda g: g.remote, False),
        (["remote"], lambda g: g.remote, False),
        (["remote", "onsite"], lambda g: True, True),
    ],
    "city": [
        ("london", lambda g: g.city == "london", False),
        (["london", "berlin"], lambda g: g.city in ("london", "berlin"), False),
        ("new york", lambda g: g.city == "new york", False),
    ],
}
DAYS = [3, 7, 14, 30, 60]
THRESHOLDS = [2, 3, 5]
UNSUPPORTED = [{"visa": "uk_sponsor"}, {"source": "sec_edgar"}, {"nonsense": "x"}]


@dataclass
class Case:
    filters: dict
    preds: list = field(default_factory=list)
    days: int = 45
    threshold: int = 1
    ignored: list = field(default_factory=list)


def build_case(rng: random.Random) -> Case:
    case = Case({})
    for key in rng.sample(list(COMPONENTS), rng.randint(1, 4)):
        value, pred, ignored = rng.choice(COMPONENTS[key])
        case.filters[key] = value
        case.preds.append(pred)
        if ignored:
            case.ignored.append(key)
    if rng.random() < 0.3:
        case.days = rng.choice(DAYS)
        case.filters["days"] = case.days
    if rng.random() < 0.25:
        case.threshold = rng.choice(THRESHOLDS)
        case.filters["threshold"] = case.threshold
    if rng.random() < 0.15:
        extra = rng.choice(UNSUPPORTED)
        case.filters.update(extra)
        case.ignored.extend(extra)
    return case


def window(gens: list[Gen], case: Case) -> dict[str, list[Gen]]:
    """Matching signals by company, as the filters say."""
    found: dict[str, list[Gen]] = {}
    for g in gens:
        if g.current and g.age + 0.5 <= case.days and all(p(g) for p in case.preds):
            found.setdefault(g.domain, []).append(g)
    return {d: gs for d, gs in found.items() if len(gs) >= case.threshold}


async def ask(api_client, user_id, filters, limit=50) -> dict:
    response = await api_client.post(
        "/v1/query-results",
        json={"user_id": str(user_id), "filters": filters, "limit": limit},
        headers=bearer("queries:read"),
    )
    assert response.status_code == 200, (filters, response.text)
    return response.json()


async def test_every_filter_combination_matches_the_ground_truth(api_client, db_session):
    gens, rows = generate()
    await store(db_session, *rows)
    by_id = {str(g.signal_id): g for g in gens}
    user = await opted_in(db_session)
    rng = random.Random(11)
    empty = 0

    cases = [build_case(rng) for _ in range(160)]
    # Every single component alone as well.
    for key, options in COMPONENTS.items():
        for value, pred, ignored in options:
            cases.append(Case({key: value}, [pred], ignored=[key] if ignored else []))

    for case in cases:
        expected = window(gens, case)
        body = await ask(api_client, user, case.filters)
        got = {item["domain"]: item for item in body["items"]}

        assert body["matched"] == len(expected), (
            case.filters,
            [(i["title"], i["signal_count"]) for i in body["items"]],
        )
        assert body["truncated"] is False
        assert body["ignored_filters"] == sorted(case.ignored), case.filters
        assert len(body["items"]) == min(50, len(expected)), case.filters
        assert set(got) <= set(expected), case.filters
        if len(expected) <= 50:
            assert set(got) == set(expected), case.filters
        scores = [item["score"] for item in body["items"]]
        assert scores == sorted(scores, reverse=True)
        for domain, item in got.items():
            assert item["signal_count"] == len(expected[domain]), case.filters
            chosen = by_id[item["signal_id"]]
            assert chosen in expected[domain], case.filters
            assert 0.0 <= item["score"] <= 1.0
        empty += not expected
    # The fuzz must exercise real result sets, not only empty ones.
    assert empty < len(cases) * 0.5


@dataclass(frozen=True)
class Profile:
    name: str
    roles: tuple[str, ...]  # target role titles
    families: frozenset[str]  # Gen.role values that fit
    stacks: frozenset[str]  # Gen.stack values that fit
    skills: tuple[str, ...]
    extra: dict = field(default_factory=dict)
    avoid: tuple[str, ...] = ()  # skills rated down twice
    senior_pass: bool = False


PROFILES = [
    Profile(
        "java backend",
        ("Backend Engineer",),
        frozenset({"backend"}),
        frozenset({"java"}),
        ("Java", "Spring"),
    ),
    Profile(
        "java fullstack",
        ("Full Stack Engineer",),
        frozenset({"fullstack", "backend", "frontend"}),
        frozenset({"java"}),
        ("Java", "Spring"),
    ),
    Profile(
        "javascript frontend",
        ("Frontend Engineer",),
        frozenset({"frontend", "fullstack"}),
        frozenset({"javascript"}),
        ("JavaScript", "React"),
    ),
    Profile(
        "javascript fullstack",
        ("Full Stack Engineer",),
        frozenset({"fullstack", "frontend", "backend"}),
        frozenset({"javascript"}),
        ("JavaScript", "Node.js"),
    ),
    Profile(
        "typescript frontend",
        ("Frontend Engineer",),
        frozenset({"frontend", "fullstack"}),
        frozenset({"typescript"}),
        ("TypeScript", "React"),
    ),
    Profile(
        "typescript backend",
        ("Backend Engineer",),
        frozenset({"backend", "fullstack"}),
        frozenset({"typescript", "javascript"}),
        ("TypeScript", "Node.js"),
    ),
    Profile(
        "python backend",
        ("Backend Engineer",),
        frozenset({"backend", "fullstack"}),
        frozenset({"python"}),
        ("Python", "Django"),
    ),
    Profile(
        "python ml",
        ("Machine Learning Engineer",),
        frozenset({"ml"}),
        frozenset({"python"}),
        ("Python",),
    ),
    Profile("go devops", ("DevOps Engineer",), frozenset({"devops"}), frozenset({"go"}), ("Go",)),
    Profile(
        "rust backend",
        ("Backend Engineer",),
        frozenset({"backend"}),
        frozenset({"rust"}),
        ("Rust",),
    ),
    Profile(
        "csharp backend",
        ("Backend Engineer",),
        frozenset({"backend"}),
        frozenset({"csharp"}),
        ("C#", ".NET"),
    ),
    Profile(
        "kotlin mobile",
        ("Mobile Engineer",),
        frozenset({"mobile"}),
        frozenset({"kotlin"}),
        ("Kotlin",),
    ),
    Profile(
        "php backend",
        ("Backend Engineer",),
        frozenset({"backend"}),
        frozenset({"php"}),
        ("PHP", "Laravel"),
    ),
    Profile(
        "python data eng",
        ("Data Engineer",),
        frozenset({"data"}),
        frozenset({"python"}),
        ("Python",),
    ),
    Profile("java qa", ("QA Engineer",), frozenset({"qa"}), frozenset({"java"}), ("Java",)),
    Profile(
        "java dev avoids javascript",
        ("Backend Engineer",),
        frozenset({"backend"}),
        frozenset({"java"}),
        ("Java", "Spring"),
        avoid=("JavaScript",),
    ),
    Profile(
        "javascript dev avoids java",
        ("Full Stack Engineer",),
        frozenset({"fullstack", "frontend", "backend"}),
        frozenset({"javascript"}),
        ("JavaScript",),
        avoid=("Java",),
    ),
    Profile(
        "typescript dev avoids php and senior",
        ("Frontend Engineer",),
        frozenset({"frontend", "fullstack"}),
        frozenset({"typescript"}),
        ("TypeScript",),
        avoid=("PHP",),
        senior_pass=True,
    ),
    Profile(
        "python backend remote only, excludes DE",
        ("Backend Engineer",),
        frozenset({"backend", "fullstack"}),
        frozenset({"python"}),
        ("Python",),
        extra={"work_preference": frozenset({"remote"}), "excluded_countries": frozenset({"DE"})},
    ),
]


STAFF = re.compile(r"staff|principal", re.I)


def grade(g: Gen, p: Profile) -> int:
    """3: stack, role and place all fit (these profiles want remote with no
    country named); 2: own role and a skill; 1: one of them; 0: neither."""
    hits = sum(s.lower() in g.words for s in p.skills)
    stack = hits > 0
    role = ROLES.get(g.role or "") == p.roles[0]
    # A title naming React reads as frontend to the matcher, so it counts as the role.
    near_role = role or bool(fit.families(g.title) & fit.families(p.roles[0]))
    if stack and near_role:
        core = role and not STAFF.search(g.title)
        return 3 if core and hits >= min(2, len(p.skills)) and g.remote and g.country is None else 2
    return int(stack or near_role)


def hidden(g: Gen, p: Profile) -> bool:
    """A learned avoid hides a post naming an avoided skill the user lacks;
    an excluded country hides posts that name only excluded countries."""
    own = {s.lower() for s in p.skills}
    if g.country and g.country in p.extra.get("excluded_countries", ()):
        return True
    return any(a.lower() in g.words and a.lower() not in own for a in p.avoid)


async def test_every_profile_gets_correct_and_accurate_results(api_client, db_session, capsys):
    gens, rows = generate()
    await store(db_session, *rows)
    by_id = {str(g.signal_id): g for g in gens}
    ids = {}
    for p in PROFILES:
        fields = {"target_roles": p.roles, "skills": p.skills, **p.extra}
        ids[p.name] = await opted_in(db_session, **fields)
        ratings = []
        if p.avoid:
            ratings += [_down(k, skills=list(p.avoid)) for k in ("r1", "r2")]
        if p.senior_pass:
            ratings += [_down(k, reasons=["too_senior"], level="senior") for k in ("s1", "s2")]
        if ratings:
            response = await api_client.put(
                f"/v1/ratings/{ids[p.name]}",
                json={"ratings": ratings},
                headers=bearer("ratings:write"),
            )
            assert response.status_code == 204

    rng = random.Random(23)
    cases = [build_case(rng) for _ in range(14)]
    cases.append(Case({"signal": "open_jobs"}, [lambda g: g.kind == HIRING]))
    report = []
    weak: list[str] = []
    for p in PROFILES:
        uid = ids[p.name]
        for case in cases:
            expected = window(gens, case)
            body = await ask(api_client, uid, case.filters)
            got = {item["domain"]: item for item in body["items"]}
            # A company stays unless every one of its matching signals is hidden.
            survive = {d: gs for d, gs in expected.items() if any(not hidden(g, p) for g in gs)}
            assert body["personalized"] is True
            assert body["matched"] == len(survive), (p.name, case.filters)
            assert set(got) <= set(survive), (p.name, case.filters)
            if len(survive) <= 50:
                assert set(got) == set(survive), (p.name, case.filters)
            scores = [item["score"] for item in body["items"]]
            assert scores == sorted(scores, reverse=True)
            for item in body["items"]:
                chosen = by_id[item["signal_id"]]
                assert chosen in expected[item["domain"]]
                assert not hidden(chosen, p), (p.name, chosen.title)
                if p.extra.get("excluded_countries"):
                    assert chosen.country not in p.extra["excluded_countries"] or not chosen.country

        # Accuracy: plain "open jobs" ranking against what truly fits.
        body = await ask(api_client, uid, {"signal": "open_jobs"}, limit=20)
        live = [g for g in gens if g.current and g.age + 0.5 <= 45 and g.kind == HIRING]
        live = [g for g in live if not hidden(g, p)]
        true_fit = {g.domain for g in live if grade(g, p) == 3}
        near = {g.domain for g in live if grade(g, p) >= 2}
        grades = [grade(by_id[i["signal_id"]], p) for i in body["items"]]
        top = {i["domain"] for i in body["items"]}
        recall = len(top & true_fit) / max(min(20, len(true_fit)), 1) if true_fit else 1.0
        ideal = min(10, len(near))
        near10 = sum(x >= 2 for x in grades[:10]) / max(ideal, 1)
        fits_first = grades[: len(true_fit)] == [3] * min(len(true_fit), 20)
        report.append((p.name, len(true_fit), recall, near10, grades[:10], body["items"][:2]))
        if recall < 1.0 or not fits_first or near10 < 0.7:
            miss = sorted(g.title for g in live if grade(g, p) == 3 and g.domain not in top)
            weak.append((p.name, round(recall, 2), round(near10, 2), fits_first, miss[:2]))

    with capsys.disabled():
        print("\nprofile | true fits | recall@20 | near-fit share@10 | top-10 grades")
        for name, n, recall, near10, g10, top2 in report:
            print(f"{name} | {n} | {recall:.2f} | {near10:.2f} | {g10}")
            for item in top2:
                print(f"    {item['score']:.2f} {item['title']} | {'; '.join(item['reasons'])}")
    for w in weak:
        print("WEAK", w)
    assert not weak, weak


async def test_a_capped_candidate_read_says_so(api_client, db_session, monkeypatch):
    gens, rows = generate(n=300, seed=3)
    await store(db_session, *rows)
    monkeypatch.setattr("app.queries.service.CANDIDATE_CAP", 40)
    user = await opted_in(db_session)

    body = await ask(api_client, user, {"signal": "open_jobs"})

    assert body["truncated"] is True
