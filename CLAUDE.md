# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

FastAPI backend of the Bobobidou mobile app (repo `KellyRoussel/Bobobidou`): Google sign-in with our own JWTs, ingredients extraction from meal photos via OpenAI vision (3 free photos per person, then a Google Play subscription managed by RevenueCat, limited per day), and account deletion (API and public HTML pages). Deployed on Google Cloud Run. It was extracted from `KellyRoussel/my-backend` and keeps its routes, so the app only switches `BACKEND_URL`.

## Commands

```bash
poetry install                          # deps (dev included) in .venv
poetry run uvicorn main:app --reload    # dev server, needs a .env (see .env.example)
poetry run pytest                       # tests, no database needed (tests/e2e skipped)
E2E_BASE_URL=http://127.0.0.1:8080 poetry run pytest tests/e2e   # against a running container, see docs/deploiement-gcp.md
poetry run alembic upgrade head         # migrations, need MIGRATION_DATABASE_URL (admin)
poetry run alembic check                # models vs database
```

Dependencies are managed with Poetry (`pyproject.toml` + `poetry.lock`, both committed; `package-mode = false`). SQLAlchemy is kept on 2.0.x: 2.1 makes `postgresql://` default to psycopg 3, we use psycopg2. Deployment: `docs/deploiement-gcp.md`. The GCP infrastructure (service account, secrets, Artifact Registry, Cloud Run service config) is Terraform in `infra/` (state in the `bobobidou-tfstate` bucket); Terraform creates the secrets but never their values, and ignores the image. The code is deployed on each push to `main` by `.github/workflows/deploy.yml` (tests, migrations, then `gcloud run deploy --source .`, built from the `Dockerfile`; auth by Workload Identity Federation restricted to that workflow on main in the `production` environment, `infra/github.tf`; built as `bobobidou-builder`, never as the default Compute account, which is Editor; actions pinned by SHA), which only changes the image: config changes go through `infra/` + `terraform apply`. `.github/workflows/tests.yml` runs on each PR (no secrets): job `test` (`pytest`), and job `e2e`, which builds the `Dockerfile` image, migrates a throwaway Postgres service from scratch (`alembic upgrade head` + `check`), runs the container as `bobobidou_app` with `tests/e2e/container.env` (host network), fails if it stops or `/health` doesn't answer, then runs `tests/e2e` against it; Google, OpenAI and RevenueCat are doubles (`tests/e2e/stubs.py`, started by the tests on port 9999, reached through the `GOOGLE_*_URL` settings, `OPENAI_BASE_URL` and `REVENUECAT_API_URL`). A new route or external call gets its e2e test and, if needed, its double. `.github/dependabot.yml` opens weekly PRs for pip/Poetry (minor + patch grouped, SQLAlchemy held on 2.0.x), Terraform providers and actions; the base image is not watched (floating `python:3.13-slim` tag).

## Architecture

- `main.py`: app and routers, `/health`, `/health/db` (`SELECT 1`, called daily by the Cloud Scheduler job of `infra/scheduler.tf` so the free Supabase project is not paused). No CORS (mobile app and server-rendered pages only)
- `endpoints/`: `authentication.py` (Google login, code exchange, refresh), `bobobidou.py` (`/bobobidou/ingredients`, `/bobobidou/subscription`, `DELETE /bobobidou/account`), `revenuecat.py` (RevenueCat webhook, authenticated by its `Authorization` header, not our JWTs), `account_deletion.py` (HTML pages at `/account/delete`, Google sign-in → confirmation, the fresh Google token is revoked)
- `dependencies/`: `tokens.py` (JWT create/decode), `auth_handler.py` (Bearer dependency, sets `request.state.user_id`), `google_auth_service.py`, `photo_quota_service.py`, `subscription_service.py`, `account_service.py`
- `models/database_models.py`: SQLAlchemy models, all in the `bobobidou` Postgres schema
- `config.py`: pydantic `BaseSettings` from env / `.env`. `database_url.py` is kept apart so Alembic does not need the backend settings

## Key conventions

- The `{app}` path parameter of the auth routes is kept for compatibility with the app: only `bobobidou` is accepted (404 otherwise). The JWTs carry `app=bobobidou` and a `type` (`access` / `refresh`); only access tokens are accepted by `auth_handler`
- Users are matched by email on login, `users.id` is our own UUID. Google tokens are never stored
- Refresh tokens are stored and rotated (`is_active` is the string `"true"`/`"false"`, old ones deactivated on each issue)
- Photo limits (`photo_quota_service.py`): non-subscribers get `FREE_TRIAL_PHOTOS` once in a lifetime (`photo_trials`, then 402 `subscription_required`), subscribers `DAILY_PHOTO_LIMIT` per UTC day, `GLOBAL_DAILY_PHOTO_LIMIT` for everyone; 429 with a `code`. Counted before calling OpenAI, refunded when the analysis fails. Counters are keyed by an HMAC (`SECRET_KEY`) of the lowercased email, not the user id (a new UUID at each account creation), with no FK to `users`: deleting and recreating an account does not reset the limit nor give a new trial
- Subscriptions (`subscription_service.py`): the RevenueCat app user id is another HMAC of the email (`subscriber_id`, distinct prefix), given to the app by `GET /bobobidou/subscription`. On each webhook the customer is re-read from the RevenueCat API v1 and its `premium` entitlement end date stored in `subscriptions` (no FK to `users`); access only reads that table. Account deletion cancels the Google Play renewal through RevenueCat (no refund, never blocks the deletion). RevenueCat is reached through `REVENUECAT_API_URL` (double in `tests/e2e/stubs.py`)
- All endpoints are async; external HTTP calls use `httpx.AsyncClient`, OpenAI uses `AsyncOpenAI`
- Database: Supabase Postgres **shared with my-backend**, `NullPool`. The backend connects as `bobobidou_app`, a role limited to the `bobobidou` schema, without DDL rights
- Migrations: this repo owns the `bobobidou` schema (version table `bobobidou.alembic_version`, `include_name` limited to the schema), my-backend owns `public` and ignores `bobobidou`. `0001_baseline` is the schema as created by my-backend (stamped, not run, on the existing database). Migrations run in the `migrate` job of the deploy workflow, before the new code, with `MIGRATION_DATABASE_URL` (admin, secret `bobobidou-migration-database-url`, readable by `github-deployer`, not by the service), never at container start. They must stay compatible with the version in production, which keeps running on the migrated database; new tables get the role's rights from the schema's default privileges
- User-facing docs (README, deployment) are in French, code and comments in English
