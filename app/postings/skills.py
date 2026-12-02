"""The technologies a job posting names. Pure: no database, no network.

A curated vocabulary rather than a model: every match is a word the
posting actually contains, so a breakdown shown to a user can be checked
against the text. The vocabulary is the one place a skills taxonomy
(ESCO, O*NET) would replace.

Each entry is a canonical name and the spellings that mean it. Matching is
whole-word and case-insensitive, except for the names that are also
ordinary English ("Go", "R", "C"): those count only when another
technology is named nearby, because a posting that says "go to the
conferences" is not asking for Go.
"""

from __future__ import annotations

import re

# Canonical name -> the spellings that mean it, longest first so that
# "node.js" is tried before "node".
VOCABULARY: dict[str, tuple[str, ...]] = {
    "Python": ("python",),
    "Django": ("django",),
    "Flask": ("flask",),
    "FastAPI": ("fastapi",),
    "Java": ("java",),
    "Spring": ("spring boot", "spring"),
    "Kotlin": ("kotlin",),
    "Scala": ("scala",),
    "JavaScript": ("javascript",),
    "TypeScript": ("typescript",),
    "Node.js": ("node.js", "nodejs", "node"),
    "React": ("react.js", "reactjs", "react"),
    "Next.js": ("next.js", "nextjs"),
    "Angular": ("angular",),
    "Vue": ("vue.js", "vuejs", "vue"),
    "Svelte": ("svelte",),
    "Go": ("golang", "go"),
    "Rust": ("rust",),
    "Ruby": ("ruby",),
    "Rails": ("ruby on rails", "rails"),
    "PHP": ("php",),
    "Laravel": ("laravel",),
    "C#": ("c#",),
    ".NET": (".net", "dotnet"),
    "C++": ("c++",),
    "Swift": ("swift",),
    "Elixir": ("elixir",),
    "SQL": ("sql",),
    "PostgreSQL": ("postgresql", "postgres"),
    "MySQL": ("mysql",),
    "MongoDB": ("mongodb", "mongo"),
    "Redis": ("redis",),
    "Elasticsearch": ("elasticsearch",),
    "DynamoDB": ("dynamodb",),
    "Snowflake": ("snowflake",),
    "Kafka": ("kafka",),
    "RabbitMQ": ("rabbitmq",),
    "Airflow": ("airflow",),
    "Spark": ("spark",),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure",),
    "GCP": ("gcp", "google cloud"),
    "Kubernetes": ("kubernetes", "k8s"),
    "Docker": ("docker",),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "Jenkins": ("jenkins",),
    "GitHub Actions": ("github actions",),
    "GraphQL": ("graphql",),
    "gRPC": ("grpc",),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
}

# Names that are also ordinary English. They need a second technology
# within NEARBY characters before they count.
AMBIGUOUS = frozenset({"Go", "Swift", "Spark", "Rust"})
NEARBY = 80

_ALIAS_NAME: dict[str, str] = {
    alias: name for name, aliases in VOCABULARY.items() for alias in aliases
}
# A plain substring test first, the precise one only for the few terms it
# finds. Matching every term's pattern against every position of a 6,000
# character description cost 21ms a posting and dominated the ranked read;
# `in` is a C scan and rules out almost the whole vocabulary at once. The
# pattern still decides: "java" is a substring of "javascript", and only
# the word-boundary check rejects it.
_ALIAS_PATTERN: dict[str, re.Pattern[str]] = {
    alias: re.compile(rf"(?<![a-z0-9+#._-]){re.escape(alias)}(?![a-z0-9+#_-])")
    for alias in _ALIAS_NAME
}


def mentioned(text: str | None) -> set[str]:
    """Every technology the text names, by canonical name."""
    if not text:
        return set()
    lowered = text.lower()
    found: set[str] = set()
    anchors: list[int] = []
    unsure: dict[str, list[int]] = {}
    for alias, name in _ALIAS_NAME.items():
        if alias not in lowered:
            continue
        if name in AMBIGUOUS:
            places = [match.start() for match in _ALIAS_PATTERN[alias].finditer(lowered)]
            if places:
                unsure.setdefault(name, []).extend(places)
            continue
        if name in found:
            continue
        places = [match.start() for match in _ALIAS_PATTERN[alias].finditer(lowered)]
        if places:
            found.add(name)
            anchors += places
    for name, places in unsure.items():
        if any(abs(place - anchor) <= NEARBY for place in places for anchor in anchors):
            found.add(name)
    return found


def canonical(skill: str) -> str | None:
    """The vocabulary's name for one of the user's own skills, or None when
    it names nothing the vocabulary knows."""
    return _ALIAS_NAME.get(skill.strip().lower())
