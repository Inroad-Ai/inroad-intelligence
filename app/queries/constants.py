from __future__ import annotations

from app.matching.constants import HIRING

DEFAULT_LIMIT = 20
MAX_LIMIT = 50
# What the database returns before the exact checks; newest first.
CANDIDATE_CAP = 5000
DEFAULT_DAYS = 45
MAX_DAYS = 365
MAX_FILTERS = 20
MAX_TERMS = 10
MAX_TERM_CHARS = 100

# The sourcing catalog's `signal` values, as stored signal types, plus any
# extra words a card needs in the text.
SIGNAL_ALIASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "funding_recent": ("funding", ()),
    "first_engineer": (HIRING, ("first engineer", "founding engineer", "first hire")),
    "open_jobs": (HIRING, ()),
    "new_jobs": (HIRING, ()),
}

# Words a company's text uses for an industry. Unlisted ones match as written.
INDUSTRY_TERMS: dict[str, tuple[str, ...]] = {
    "ai": ("ai", "artificial intelligence", "machine learning", "llm", "ml"),
    "fintech": ("fintech", "payments", "banking", "financial"),
    "saas": ("saas", "b2b software", "cloud software"),
    "developer_tools": ("developer tools", "devtools", "developer platform", "sdk"),
    "cybersecurity": ("cybersecurity", "security", "infosec"),
    "healthtech": ("healthtech", "health", "medical", "clinical"),
    "climate_tech": ("climate", "clean energy", "carbon", "sustainability"),
    "robotics": ("robotics", "robot", "autonomous"),
    "ecommerce": ("ecommerce", "e-commerce", "retail", "marketplace"),
    "blockchain": ("blockchain", "crypto", "web3", "defi"),
}
# Too broad to narrow anything.
BROAD_INDUSTRIES = frozenset({"software", "tech"})

ROLE_TERMS: dict[str, tuple[str, ...]] = {
    "backend": ("backend", "back-end", "back end"),
    "frontend": ("frontend", "front-end", "front end"),
    "machine learning": ("machine learning", "ml"),
    "devops": ("devops", "sre", "site reliability", "platform engineer"),
    "product design": ("product designer", "product design", "ux"),
    "engineer": ("engineer", "engineering"),
}

REGIONS: dict[str, frozenset[str]] = {
    "EU": frozenset(
        [
            "AT",
            "BE",
            "BG",
            "HR",
            "CY",
            "CZ",
            "DK",
            "EE",
            "FI",
            "FR",
            "DE",
            "GR",
            "HU",
            "IE",
            "IT",
            "LV",
            "LT",
            "LU",
            "MT",
            "NL",
            "PL",
            "PT",
            "RO",
            "SK",
            "SI",
            "ES",
            "SE",
        ]
    ),
}

# Filters the opportunity feed has no data for. They are reported, not applied.
UNSUPPORTED_FILTERS = frozenset({"source", "visa"})
