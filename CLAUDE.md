# CLAUDE.md

This file defines how you work in this repository. Read it before making any
change.

## What this project is

Inroad's intelligence service: matching and recommendation (BC-13) and caps
(BC-14) from `inroad-docs`'s `docs/six-month-plan.md`. One of the repos under
the `Inroad-Ai` GitHub org (`inroad-api`, `inroad-web`, `inroad-sourcing`,
`inroad-intelligence`, plus `inroad-docs`). It is called only by
`inroad-api`, never by the browser, and it calls only `inroad-sourcing`.

It runs two features. The **opportunity feed**: it reads sourcing's
public signal feed, scores every new signal against each opted-in user's
profile snapshot, and keeps the best as matches with their reasons. The
design and every contract are in `inroad-docs`'s
`docs/architecture/opportunity-feed.md`; read it before changing a rule, a
route or a table here. And **learning from ratings** (`app/ratings/`): the
facts of the roles a user rated in inroad-api, and the patterns learned from
them (`docs/proposals/match-ratings-2026-11-05.md` in inroad-docs). And **domain
queries** (`app/queries/`): a read that runs a sourcing catalog query's filters
over the stored opportunities, ranked for one user by deterministic rules.
No LLM, no table of its own.

## What this service owns

- **Profile snapshots** (`intel.profiles`): the minimum `inroad-api` pushes
  for an opted-in user - target roles, skills, location, work preference,
  saved company domains, years worked (a number inroad-api works out) and
  the country codes the user left out.
  Nothing else: no resume text, work history, name or contact details.
  A hiring match must pass `app/matching/fit.py` (role family and stack,
  level for the years, where the remote work is open), the same rules as
  inroad-api's `match_fit`; change both together. A snapshot exists only
  while the user is opted in.
- **Opportunities** (`intel.opportunities`): a copy of sourcing's public
  signal fields, keyed by `signal_id`.
- **Matches and feedback** (`intel.matches`, `intel.feedback`): one match per
  (user, signal), with its score and reasons; the actions the user took on it.
- **The sourcing cursor** (`intel.feed_cursors`).
- **Ratings** (`intel.ratings`): per user, each rated job's facts (domain,
  role family, skills, country, workplace, level), the verdict, reasons and
  time. Never the profile. `PUT /v1/ratings/{user_id}` replaces the user's
  whole set (an empty one forgets them); `GET /v1/preferences/{user_id}`
  returns what `app/ratings/learning.py` learns from them: pure,
  deterministic, at least `MIN_EVIDENCE` ratings agreeing and none
  contradicting. Rating is the user's consent; there is no opt-in flag.

## What this service does NOT own

Users, auth, settings, notifications and their delivery (`inroad-api`),
anything that fetches the outside world (`inroad-sourcing`), and outreach.
It never calls `inroad-api`: the API pushes snapshots and pulls matches, so
there is no call cycle. If a task here starts needing one of these, stop and
flag it.

## Architecture rules

Organized by feature, not by layer (unlike `inroad-api` and
`inroad-sourcing`, which grew up layer-first): each feature is one package
holding its own HTTP, logic, data access, models and schemas, so a change to
one feature stays in one folder. Modelled on the widely used FastAPI
best-practices layout (zhanymkanov/fastapi-best-practices, after Netflix
Dispatch).

```
app/
  main.py            app wiring: routers, error handlers, lifespan
  models.py          every table imported once, for Alembic and the schema test
  core/              shared: settings, database (sessions, SessionFactory,
                     db_clock), models (Base, `intel` schema), errors,
                     logging, pagination (keyset cursors)
    security/        A-03: verifier, trusted keys, token signer, route dependency
  health/            GET /health
  profiles/          opted-in users' snapshots (PUT/DELETE /v1/profiles)
  opportunities/     sourcing's signal feed: client, ingest, stored copies
  matching/          scoring rules, caps, matches and feedback
                     (GET /v1/matches, POST /v1/feedback)
  jobs/              the arq worker and the cron that ties ingest to matching
tests/               mirrors app/: core/, profiles/, opportunities/,
                     matching/, jobs/; shared builders in tests/support/
```

Inside a feature, the files have fixed jobs:

- `router.py` - HTTP only. Parse, call the service, return. No SQL.
- `service.py` - business logic; does not know it runs behind FastAPI.
- `repository.py` - the only code that touches Postgres for that feature's
  tables. Every query against a user table filters by `user_id` unless it is
  a deliberate cross-user read for scoring or the match feed, and those say
  so in their docstrings (`all_profiles`, `needing_backfill`, `page`).
- `models.py` - SQLAlchemy models on `app.core.models.Base`.
- `schemas.py` - every request, response and external payload, as Pydantic.
- `constants.py`, `client.py` (an outside service), `scoring.py` (pure
  rules: no I/O; the one place a learned ranker would replace) as needed.

A feature uses another through its module by name
(`from app.matching import repository as matching_repository`), never by
reaching into its tables. A feature owns its tables: profiles asks matching
to delete a user's matches, it does not delete them itself. `core/` imports
no feature. A new feature is a new package with the same file names, plus a
line in `app/models.py` if it has tables.

## Security boundary

Every `/v1` route needs an A-03 service token from `inroad-api`: an Ed25519
JWT verified against `SERVICE_AUTH_TRUSTED_ISSUERS`, audience
`inroad-intelligence`, the caller in `INTELLIGENCE_CALLERS`, and the route's
scope (`profiles:write`, `matches:read`, `feedback:write`, `ratings:write`,
`preferences:read`, `queries:read`). No keys
configured means every authenticated route answers 503. Never add a path that
admits a request without a verified token.

Calling sourcing, this service signs its own tokens (issuer
`inroad-intelligence`, `SERVICE_TOKEN_*`, scope `signals:read`). Sourcing
trusts its public key and lists it in `SIGNAL_READ_CALLERS`. Generate a key
pair with `uv run python scripts/generate_service_keypair.py`.

Validation errors never echo the request body: a snapshot is user data.

## Admin endpoints

`app/admin/` serves `/internal/admin/*` to the admin deployment of
`inroad-api` only (`ADMIN_CALLERS`, `admin:read` / `admin:write`): today's
totals, one user's feed, and deleting one user's snapshot, matches and
feedback. It reads through the other features' repositories, never their
tables. Write routes require the `Inroad-Admin-Actor` and
`Inroad-Admin-Reason` headers.

## Database rules

- PostgreSQL through SQLAlchemy 2.0 async and asyncpg.
- Every schema change is a migration in `alembic/versions/`, only touching
  the `intel` schema. `Base.metadata.create_all` is never called.
- No foreign key to another service's schema. `signal_id` and `user_id` are
  plain ids owned elsewhere.
- Opting out or deleting an account (`DELETE /v1/profiles/{user_id}`)
  removes the snapshot, matches and feedback in one transaction.

## Background jobs

- arq + Redis on its own queue (`ARQ_QUEUE_NAME`, default
  `arq:intelligence`); never the default queue another service drains.
- The worker (`arq app.jobs.worker.WorkerSettings`) is its own process and
  configures its own logging.
- `ingest_and_match` does nothing unless `OPPORTUNITY_MATCHING_ENABLED=true`.
  Ingest is idempotent by `signal_id` and re-reads a 15-minute lookback;
  matching is idempotent by (user, signal).

## Secrets

Real secrets live in `.env` only, never committed. `.env.example` holds
placeholders. The private signing key is this service's own; it is never
shared with another service.

## Naming conventions

Python snake_case; plural snake_case tables under `intel`.

## What not to build without being asked

Learned ranking beyond the ratings rules (inroad-api applies them),
embeddings, email or push delivery, user-adjustable weights, non-hiring
matches beyond saved companies. See section 7 of
`docs/architecture/opportunity-feed.md`.

## Testing

Run `uv run pytest`, `uv run mypy app tests scripts` and `uv run ruff check .`
before committing. Database tests run against `INTEL_TEST_DB_NAME` (default
`inroad_intel_test`), each in a rolled-back transaction.
`tests/conftest.py` blanks the signing key and trusted issuers, turns
matching off and refuses any non-loopback connection, whatever `.env` holds.
Sourcing is always `tests/support/fake_sourcing.py` behind
`httpx.MockTransport`. Never weaken those fixtures.

## What's tracked vs local only

Tracked: `app/`, `alembic/versions/`, `tests/`, `scripts/`, `.env.example`,
`Dockerfile`, `pyproject.toml`, `uv.lock`, config files, `CLAUDE.md`,
`README.md`. Never tracked: `.env`, `.venv/`, caches.

## Voice

Direct, plain, not corporate. Write like an engineer explaining something to
another engineer.
