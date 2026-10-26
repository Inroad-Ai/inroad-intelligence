# inroad-intelligence

Matching and recommendation for Inroad. Today: the opportunity feed. It reads
`inroad-sourcing`'s public signal feed, scores every new signal against each
opted-in user's profile snapshot, and keeps the best as matches with the
reasons a person can check. `inroad-api` pushes the snapshots, pulls the
matches into in-app notifications, and forwards what the user did with them.

Design and contracts: `inroad-docs/docs/architecture/opportunity-feed.md`.

## Layout

One package per feature, each with its own `router.py`, `service.py`,
`repository.py`, `models.py` and `schemas.py`; shared code in `app/core/`.
Tests mirror it. See `CLAUDE.md` for the rules.

```
app/core/            settings, database, models base, errors, logging, pagination, security/
app/profiles/        opted-in users' snapshots
app/opportunities/   sourcing's signal feed: client, ingest, stored copies
app/matching/        scoring rules, caps, matches and feedback
app/jobs/            the arq worker and its cron
```

## API

All `/v1` routes need an A-03 service token from `inroad-api` (audience
`inroad-intelligence`).

| Route | Scope | |
|---|---|---|
| `PUT /v1/profiles/{user_id}` | `profiles:write` | Opted in, with this snapshot. 204 |
| `DELETE /v1/profiles/{user_id}` | `profiles:write` | Opted out or deleted: removes snapshot, matches, feedback. 204 |
| `GET /v1/matches?cursor=&limit=` | `matches:read` | New matches across users, oldest first; resume from `next_cursor` |
| `POST /v1/feedback` | `feedback:write` | `{user_id, match_id, action}`, action `seen` / `opened` / `researched` / `dismissed`. 204 |
| `GET /health` | none | |

## Matching rules (v1)

- A signal from a company the user saved always matches.
- A hiring post matches when at least half of one target role's words appear
  in it and `0.6 * role_fit + 0.25 * skills(<=3)/3 + 0.15 * work_mode >= 0.5`.
  A user who wants only remote work never sees a post that does not say
  remote.
- A dismissed company is never matched again for that user.
- At most 3 matches per user per UTC day, best first, and one per company
  per user in 30 days. A new profile is scored against the last 45 days.

## Local setup

```bash
uv sync
cp .env.example .env   # then fill in DATABASE_URL, REDIS_URL and the keys
uv run python scripts/generate_service_keypair.py
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8002
uv run arq app.jobs.worker.WorkerSettings
```

The key pair script prints this service's `SERVICE_TOKEN_*` lines and the
entry to add to `inroad-sourcing`'s `SERVICE_AUTH_TRUSTED_ISSUERS` (also add
`inroad-intelligence` to sourcing's `SIGNAL_READ_CALLERS`). Add
`inroad-api`'s public key to this service's `SERVICE_AUTH_TRUSTED_ISSUERS`.
Set `OPPORTUNITY_MATCHING_ENABLED=true` to run the cron.

The full local stack (`inroad-docs/local/inroad-local.sh`) starts this
service and its worker with the others.

## Tests

```bash
uv run pytest
uv run mypy app tests scripts
uv run ruff check . && uv run ruff format --check .
```

Tests use a real Postgres (`INTEL_TEST_DB_NAME`, default
`inroad_intel_test`) in rolled-back transactions and never touch the network.

## Docker

```bash
docker build -t inroad-intelligence .
docker run --env-file .env -p 8002:8002 inroad-intelligence
docker run --env-file .env inroad-intelligence arq app.jobs.worker.WorkerSettings
```
