<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/introlee-logo-dark.png">
    <img alt="Introlee" src=".github/assets/introlee-logo-light.png" height="56">
  </picture>
</p>

<h3 align="center">introlee-intelligence</h3>

<p align="center">
  Introlee's matching service: public company signals scored against opted-in profiles.
</p>

<p align="center">
  <a href="https://introlee.com">introlee.com</a> ·
  <a href="https://github.com/Introlee/introlee-docs">Docs</a> ·
  <a href="https://github.com/Introlee/introlee-intelligence/issues">Issues</a> ·
  <a href="https://github.com/Introlee/introlee-api/blob/staging/CONTRIBUTING.md">Contributing</a> ·
  <a href="https://www.devweekends.com/dwosi">DWOSI</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-FSL--1.1--Apache--2.0-blue" alt="FSL-1.1-Apache-2.0 license"></a>
  <a href="https://github.com/Introlee/introlee-intelligence/actions/workflows/ci.yml"><img src="https://github.com/Introlee/introlee-intelligence/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://www.devweekends.com/dwosi"><img src="https://img.shields.io/badge/part%20of-DWOSI-f2a91c" alt="Part of DWOSI"></a>
</p>


Introlee's matching service. It reads public company signals from
`introlee-sourcing`, scores each new one against every opted-in user's profile
snapshot, and keeps the best as matches with reasons a person can check.

Introlee is a platform for job seekers: you build a profile once, and it finds
companies that fit you, researches each one, and drafts the outreach. This
repo decides which public opportunities are worth a user's attention.

## How it fits

```
introlee-web (Next.js) ──> introlee-api (FastAPI + arq worker) ──> introlee-sourcing (public company data)
                                     └──> introlee-intelligence (opportunity feed) ──> introlee-sourcing
```

- Only [`introlee-api`](https://github.com/Introlee/introlee-api) calls this
  service, never the browser; its admin deployment signs as `inroad-admin`.
  It pushes profile snapshots for users who opted in, pulls new matches, and forwards what the user did with them. This
  service never calls `introlee-api`.
- A snapshot holds target roles, skills, location, work preference, saved
  company domains, years of experience (one number) and countries the user
  left out. Never resume text, work history, name or contact details; any
  extra field is rejected.
- It reads [`introlee-sourcing`](https://github.com/Introlee/introlee-sourcing)'s
  signal feed (`GET /v1/company-signals/feed`) with its own signed token. It
  fetches nothing else from the outside world.

Also see [`introlee-web`](https://github.com/Introlee/introlee-web) and the design in
[intelligence service](https://github.com/Introlee/introlee-docs/blob/main/docs/architecture/services/intelligence.md).

## What it does

- **Opportunity feed.** An arq cron runs every 10 minutes. It reads new
  signals from sourcing (re-reading a 15-minute lookback, idempotent by
  `signal_id`), scores them against every snapshot, and stores matches
  (idempotent by user and signal). New or changed profiles are also scored
  against the last 45 days of current signals. The cron does nothing unless
  `OPPORTUNITY_MATCHING_ENABLED=true`.
- **Learning from ratings.** `introlee-api` sends the facts of roles a user rated
  up or down (domain, role family, skills, country, workplace, level, reasons).
  This service returns the patterns in them as plain counted rules. A pattern
  needs at least 2 ratings agreeing and none contradicting. `introlee-api`
  applies them.

No LLM and no paid APIs: every rule is plain Python you can read and test.

## API

Every `/v1` route needs a service token from `introlee-api`: an Ed25519 JWT
checked against `SERVICE_AUTH_TRUSTED_ISSUERS`, audience
`inroad-intelligence`, caller listed in `INTELLIGENCE_CALLERS`, and the
route's scope. With no trusted issuers configured, every `/v1` route answers
503.

| Route | Scope | What it does |
|---|---|---|
| `PUT /v1/profiles/{user_id}` | `profiles:write` | User opted in, with this snapshot. 204 |
| `DELETE /v1/profiles/{user_id}` | `profiles:write` | Opted out or deleted: removes snapshot, matches and feedback. 204 |
| `GET /v1/matches?cursor=&limit=` | `matches:read` | New matches across users, oldest first; `limit` 1-200, default 100; resume from `next_cursor` |
| `POST /v1/feedback` | `feedback:write` | `{user_id, match_id, action}`, action `seen`, `opened`, `researched` or `dismissed`. 204, or 404 if the match is not that user's |
| `PUT /v1/ratings/{user_id}` | `ratings:write` | Replaces the user's ratings; an empty list forgets them. 204 |
| `GET /v1/preferences/{user_id}` | `preferences:read` | What the ratings say: companies, skills, role families, countries and workplaces to avoid or prefer, with the count behind each |
| `POST /v1/query-results` | `queries:read` | Runs a sourcing catalog query's filters for one user over the stored opportunities, one ranked row per company with reasons. The body may carry the caller's profile snapshot, which is used for ranking and kept when it changed; without one the stored copy is used. A `source` filter (a public register such as `sec_edgar`) keeps only companies that register named, read from sourcing's `GET /v1/register-discoveries/feed`; if that feed is down the call is a 503 rather than unfiltered results. A `visa` filter (`uk_sponsor` or `nl_sponsor`) keeps only domains on that sponsor register, read from sourcing's `GET /v1/visa-sponsors/domains`, with the same 503 rule |
| `GET /health` | none | `{"status": "ok"}` |

The admin routes are for the IntroLee admin panel. Only a token whose subject is
`inroad-admin` opens them, whatever `INTELLIGENCE_CALLERS` holds, and they return
counts, times and job states, never a user's data. They read the worker's Redis
and answer 503 `queue_unavailable` when it is down.

| Route | Scope | What it does |
|---|---|---|
| `GET /admin/v1/status` | `admin:read` | Jobs waiting and running, and whether the worker is alive |
| `GET /admin/v1/feed` | `admin:read` | Stored totals, feed positions, the build's state and how the last one ended |
| `GET /admin/v1/jobs` | `admin:read` | The last build as a job run; earlier runs are not kept |
| `POST /admin/v1/feed/rebuild` | `admin:write` | Queues a build now. 202 with `queued`, or `already_running` when one is queued or running |

## How matching works

The rules live in `app/matching/scoring.py`, `fit.py` and `constants.py`.

- A signal of any type from a company the user saved always matches (score 1.0).
- Other signals match only if they are hiring posts, and only if all of these hold:
  - At least half of one target role's words are in the post's first line,
    and not only generic words like "engineer".
  - The role family and stack fit (an Android or PHP post is not a match for
    a backend Python developer).
  - The level fits the years worked: staff and principal need 7+, senior 3+,
    junior roles are for under 3.
  - The user can work there: remote open to their country or worldwide, a
    bare "remote" at half weight, onsite or hybrid in their country, or a
    visa or relocation mention for users open to relocating. A post naming
    only countries the user left out never matches.
  - `0.6 * role_fit + 0.25 * min(skills, 3)/3 + 0.15 * place_weight >= 0.5`.
- A company the user dismissed is never matched again for that user.
- Caps: at most 3 matches per user per UTC day, best first, and one per
  company per user in 30 days. The same signal is never matched twice.

## Tech stack

Python 3.11+ (CI and Docker use 3.12), FastAPI, SQLAlchemy 2.0 async + asyncpg,
Alembic, PostgreSQL (`intel` schema), arq on Redis, PyJWT (Ed25519), httpx; uv,
pytest, ruff, mypy.

## Getting started

### Prerequisites

Python 3.11+, [uv](https://docs.astral.sh/uv/), PostgreSQL (CI uses 15), and
Redis for the worker only. For real data, a running `introlee-sourcing` and an
`introlee-api` to call this service.

### Setup

```bash
uv sync
cp .env.example .env    # then set DATABASE_URL and the keys below
uv run alembic upgrade head
```

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ENV` | `development` | `development`, `staging` or `production`. Outside development `DATABASE_URL` is required |
| `LOG_LEVEL` | `INFO` | |
| `DATABASE_URL` | empty | `postgresql+asyncpg://...` |
| `REDIS_URL` | `redis://localhost:6379` | The worker and the admin routes |
| `ARQ_QUEUE_NAME` | `arq:intelligence` | Must not be empty or arq's shared `arq:queue` |
| `SERVICE_AUTH_TRUSTED_ISSUERS` | empty | JSON list of public keys allowed to call this service; empty means 503 |
| `INTELLIGENCE_CALLERS` | `[]` (example sets `["inroad-api"]`) | Callers allowed on `/v1` |
| `SOURCING_BASE_URL` | empty (example `http://127.0.0.1:8001`) | Where the signal feed lives |
| `SOURCING_TIMEOUT_SECONDS` | `15` | Not in `.env.example`; 0-60 |
| `SERVICE_TOKEN_ISSUER` | `inroad-intelligence` | This service's own token identity |
| `SERVICE_TOKEN_KEY_ID`, `SERVICE_TOKEN_PRIVATE_KEY` | empty | This service's signing key, for calling sourcing |
| `SERVICE_TOKEN_LIFETIME_SECONDS` | `120` | Not in `.env.example`; 60-900 |
| `OPPORTUNITY_MATCHING_ENABLED` | `false` | The cron does nothing unless `true` |

### Keys

Two key pairs are involved:

- **Calls into this service.** `introlee-api` signs them. Its key pair comes from
  `introlee-api`'s `scripts/generate_service_keypair.py`; put its public key entry
  in this service's `SERVICE_AUTH_TRUSTED_ISSUERS`, e.g.
  `[{"issuer": "inroad-api", "subjects": ["inroad-api"], "keys": {"<kid>": "<public key>"}}]`.
  For the admin panel, append the same kind of entry for `inroad-admin`.
  No script here mints a token by hand; tests build theirs in
  `tests/support/service_tokens.py`.
- **Calls to sourcing.** Run `uv run python scripts/generate_service_keypair.py`.
  It prints this service's `SERVICE_TOKEN_*` lines and the entry to append to
  `inroad-sourcing`'s `SERVICE_AUTH_TRUSTED_ISSUERS`. Also add
  `inroad-intelligence` to sourcing's `SIGNAL_READ_CALLERS`.

### Run

```bash
uv run uvicorn app.main:app --port 8002
uv run arq app.jobs.worker.WorkerSettings    # needs Redis and OPPORTUNITY_MATCHING_ENABLED=true to do anything
```

The full local stack script in `introlee-docs` (`local/introlee-local.sh`) starts
this service and its worker with the others.

### Tests

```bash
uv run pytest
uv run mypy app tests scripts
uv run ruff check . && uv run ruff format --check .
```

Tests need Postgres only (no Redis). Using the server in `DATABASE_URL`, they
create and migrate `inroad_intel_test` (override with `INTEL_TEST_DB_NAME`)
and roll back each test's transaction. Non-loopback connections fail the test,
sourcing is faked (`tests/support/fake_sourcing.py`), and keys, trusted
issuers and matching are off whatever `.env` holds. CI runs the same checks.

### Docker

```bash
docker build -t introlee-intelligence .
docker run --env-file .env -p 8002:8002 introlee-intelligence
docker run --env-file .env introlee-intelligence arq app.jobs.worker.WorkerSettings
docker run --env-file .env introlee-intelligence alembic upgrade head
```

## Project structure

One package per feature, each with its own `router.py`, `service.py`,
`repository.py`, `models.py` and `schemas.py`. Tests mirror `app/`.

```
app/core/            settings, database, models base, errors, logging, pagination, security/
app/health/          GET /health
app/profiles/        opted-in users' snapshots
app/opportunities/   sourcing's signal feed: client, ingest, stored copies
app/matching/        scoring and fit rules, caps, matches and feedback
app/ratings/         rated roles and the preferences learned from them
app/queries/         runs a catalog query's filters for a user, ranked by profile and preferences
app/admin_panel/     what the admin panel reads and runs here
app/jobs/            the arq worker, its cron and the note of the last build
alembic/versions/    migrations, `intel` schema only
scripts/             key pair generator, malware-scan hooks
tests/support/       token, factory and fake-sourcing helpers
```

## Known gaps

- No data on its own: without `introlee-sourcing`'s feed there is nothing to
  match, and without `introlee-api` nobody pushes profiles or reads matches.
- Matching only covers hiring posts and saved companies; other signal types
  from unsaved companies are ignored.
- The fit rules duplicate `introlee-api`'s `match_fit`; a change has to be made
  in both.

## Contributing

There is no CONTRIBUTING.md in this repo; the shared guide is in
[introlee-api](https://github.com/Introlee/introlee-api/blob/staging/CONTRIBUTING.md).
Issues labelled `good first issue` are a good place to start. Run
`bash scripts/install-malware-hooks.sh` once after cloning.

## Security

Report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## License

Introlee is source-available, not open source. The code is licensed under the [Functional Source License, Version 1.1, Apache 2.0 Future License](LICENSE) (FSL-1.1-Apache-2.0). You may read, run, modify and contribute to it for any purpose except a Competing Use, meaning a commercial product or service that substitutes for Introlee. Two years after each release, that release becomes available under Apache-2.0.

The Introlee name and logo are not covered by the license: see [TRADEMARKS.md](TRADEMARKS.md). Dependency licenses are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Please read the [Code of Conduct](CODE_OF_CONDUCT.md) before contributing.

---

<p align="center">
  <a href="https://www.devweekends.com/dwosi">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://www.devweekends.com/brand/dw-wordmark-white.png">
      <img alt="Dev Weekends" src="https://www.devweekends.com/brand/dw-wordmark-black.png" height="32">
    </picture>
  </a>
</p>

<p align="center">
  <strong>Introlee is part of <a href="https://www.devweekends.com/dwosi">DWOSI</a>, the Dev Weekends Open Source Initiative.</strong><br>
  DWOSI is an initiative of <a href="https://devweekends.com/">Dev Weekends</a>. Free and open to every contributor.
</p>

<p align="center">
  <a href="https://devweekends.com/">Website</a> ·
  <a href="https://www.devweekends.com/dwosi">DWOSI</a> ·
  <a href="https://www.linkedin.com/company/devweekends/">LinkedIn</a> ·
  <a href="https://www.instagram.com/devweekends">Instagram</a> ·
  <a href="https://www.youtube.com/@devweekends">YouTube</a> ·
  <a href="https://discord.gg/Cy7Rgkf4Up">Discord</a>
</p>

<p align="center">
  Maintained by <strong>Abdul Moiz</strong> ·
  <a href="https://github.com/Abdul-Moiz31">GitHub</a> ·
  <a href="https://www.linkedin.com/in/im-abdulmoiz/">LinkedIn</a> ·
  <a href="https://medium.com/@iam-abdulmoiz">Medium</a> ·
  <a href="https://iamabdul-moiz.vercel.app/">Portfolio</a><br>
  <a href="mailto:abdul.moiz@devweekends.com">abdul.moiz@devweekends.com</a> ·
  <a href="mailto:abdulmoiz3140@gmail.com">abdulmoiz3140@gmail.com</a>
</p>
