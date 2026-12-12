# ZAZOR — Implementation Tasks

Execute **in order** unless a task says otherwise. One task = one PR/commit series (Conventional Commits).
Tick the checkbox when its **Acceptance** list is fully satisfied. Spec references (§) point to `DESIGN.md`.
If a task reveals a gap in `DESIGN.md`, update `DESIGN.md` in the same PR and note it in the PR description.

Legend: **Dep** = prerequisite tasks · **AC** = acceptance criteria (all must pass).

---

## Phase 0 — Repo & scaffolding

### [x] T0.1 Monorepo restructure
- Dep: —
- Move the existing Vite project into `frontend/`; update the Windows launcher (`cd /d "%~dp0frontend"`), root `README.md` (new structure, quick start), `.gitignore` (node_modules, dist, `.env`, `__pycache__`, `.venv`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`), and add `.editorconfig`.
- Copy `AGENTS.md`, `DESIGN.md`, `TASKS.md` to repo root.
- AC: `cd frontend && npm ci && npm run build` passes; `.cmd` still launches dev server on port 5180; no stale references to the former frontend `app/` path remain (backend module paths such as `backend/app/` are valid).

### [x] T0.2 Backend scaffold
- Dep: T0.1
- `backend/` with `uv`, `pyproject.toml` (ruff, mypy strict, pytest, pytest-asyncio config per §14), `app/main.py` (factory + lifespan), `config.py` (pydantic-settings, all vars from §4), `errors.py` (problem+json handlers + `AppError` hierarchy), JSON logging + request-id middleware, `GET /healthz`.
- `Makefile` targets: `dev` (uvicorn --reload :8000), `test`, `lint`, `fmt`, `typecheck`, `migrate`, `db-up`, `openapi`. `docker-compose.yml` with Postgres (same major as Neon). `.env.example`.
- AC: `make lint typecheck test` green; `curl :8000/healthz` → 200; OpenAPI served at `/api/v1/openapi.json`; docs UI disabled when `ENV=prod`.

### [x] T0.3 Database layer & migrations
- Dep: T0.2
- `db.py`: async engine/session factory; pool size 3/overflow 2; `pool_pre_ping`; connect timeout ≥ 15 s; **Neon/PgBouncer quirks from §4** (statement cache off, `sslmode`→`ssl`).
- Alembic (async env, naming convention, `DATABASE_URL_DIRECT` preferred), `Base` with common mixins (`created_at`, `updated_at`), `citext` + `pgcrypto`/`gen_random_uuid` enabled in the first migration.
- Test fixtures: session-scoped Postgres testcontainer, migrations applied once, per-test isolation, `httpx.AsyncClient(ASGITransport)` fixture.
- AC: `alembic upgrade head` and `downgrade base` both succeed on a clean DB; a trivial integration test runs against the container; `/readyz` does `SELECT 1`.

---

## Phase 1 — AuthN, RBAC, audit

### [x] T1.1 Identity schema + RBAC seed
- Dep: T0.3
- Models + migration for `users, roles, permissions, role_permissions, user_roles, refresh_tokens, audit_log` (§5.1).
- `modules/rbac/catalog.py`: the permission catalog and role→permission map from §7.2 as the single source of truth; idempotent `seed_rbac(session)`.
- Add the TODO comment #4 from §13 in `modules/rbac/`.
- AC: seed twice → no duplicates; test asserts `user` has no `admin:*`, `superadmin` has all; constraints (unique email case-insensitive) tested.

### [x] T1.2 Security primitives
- Dep: T0.2
- `security.py`: Argon2id hash/verify/needs-rehash (thread-pooled), dummy-hash helper for timing equalization, JWT encode/decode (HS256, claims per §6.2), refresh token generator + `sha256` hasher, constant-time compare.
- Provide `scripts/bench_hash.py` that prints ms per hash; document chosen parameters in `docs/DEPLOY.md` (placeholder until T5.4).
- AC: unit tests (valid/expired/tampered JWT, wrong secret, rehash path); `mypy --strict` clean; no secrets logged.

### [x] T1.3 Auth service & endpoints
- Dep: T1.1, T1.2
- Implement §6.1 endpoints in `modules/auth/{router,service,repo,schemas}.py` incl. refresh rotation + **reuse detection**, cookie settings (§6.2), `REGISTRATION_ENABLED`, password policy, email normalization, change-password (revokes other sessions).
- **Add the required TODO comments #1, #2, #3 exactly as in §13** at the specified locations.
- AC: integration tests for every flow in §14 "Auth flow tests"; `Set-Cookie` attributes asserted (HttpOnly, SameSite=Strict, Path, Secure in prod); login failure responses identical for unknown email vs wrong password (status + body); `grep -rn "TODO(auth)\|TODO(security)"` shows all required comments.

### [x] T1.4 Authorization dependencies & matrix harness
- Dep: T1.3
- `deps.py`: `get_session`, `current_user` (JWT → user + permissions in one query; rejects inactive), `require(permission)`.
- `tests/authz/test_matrix.py`: enumerates routes from the OpenAPI schema; each route must be declared in a `MATRIX` dict (path+method → expected statuses for anonymous / user_A / user_B-on-A's-object / superadmin) or the test fails.
- AC: matrix harness works with the routes that exist so far; adding an undeclared route fails the test (prove it in a test).

### [x] T1.5 Audit service
- Dep: T1.1
- `modules/audit/service.py` with `record(session, actor, action, target_type?, target_id?, meta?)`; request context (ip via proxy headers, user agent) captured by a dependency/middleware. Wire events for auth flows (§10).
- AC: tests assert events are written in the same transaction (rollback removes them) and that passwords/tokens never appear in `meta`.

### [x] T1.6 Superadmin bootstrap
- Dep: T1.3, T1.5
- `bootstrap.py` per §6.3 steps 1–2 and 4 (demo seed hook stubbed, implemented in T2.11); called from lifespan; TODO comment #2 present.
- AC: tests — creates superadmin; second run no-op; changed env password → rotated + sessions revoked + audit event; missing env: warning in `local/test`, startup failure in `prod`; `register` with `SUPERADMIN_EMAIL` → 409; superadmin role re-added if removed.

---

## Phase 2 — Domain

### [x] T2.1 Pure domain library
- Dep: T0.2
- `domain/money.py` (quantize helpers, `Decimal` context), `time.py` (tz day/month ranges, DST-safe), `banks.py` (port `BANKS` names + `canonicalBank` alias logic from `frontend/src/lib/banks.ts`), `fees.py` (§8.3), `limits.py` (§8.5 tone/usage math on plain data), `stats.py` (§8.7).
- AC: table-driven unit tests for every function incl. edge cases listed in §14; zero I/O imports (enforced by an import-linter style test or a simple AST test).

### [x] T2.2 Domain schema
- Dep: T1.1
- Models + migrations for `user_settings, limit_groups, cards, balance_checkpoints, deals, deal_allocations, expenses, warm_notes, plans` (§5.2) with all CHECKs, partial unique indexes, FKs (§5.3).
- AC: migration up/down clean; tests prove CHECK/unique constraints reject bad rows (negative amounts, two checkpoints subjects, duplicate idempotency key per owner, same key different owners allowed).

### [x] T2.3 Settings, cards, limit groups
- Dep: T2.2, T1.4, T2.1
- Endpoints per §9: `/settings`, `/cards` (+ embedded `limitGroup`, `balance`, `usage`, `tone` — usage/balance can be stubbed `null` until T2.5/T2.6 but the schema must be final), `/limit-groups/{id}`, `PUT /cards/{id}/balance`. ETag/If-Match on cards & limit groups. Card create joins/creates the bank's limit group (FOP gets own group). Settings row auto-created on user registration.
- AC: CRUD happy/failure tests; 412/428 behavior; delete → 409 when allocations exist; cross-tenant 404; authz matrix entries added.

### [x] T2.4 Deals
- Dep: T2.3
- `POST/GET/PATCH /deals`, `GET /deals/{id}`, `void`, `restore`, `POST /deals/preview` (§8.3–8.5, §9). Validations §8.4. Idempotency-Key. `posted_at` immutable. Derived fields on every response. Cursor pagination + filters.
- Limit warnings may call a stub until T2.5 lands — then wire them (see T2.5 AC).
- AC: validation tests (allocation sum mismatch, archived card, other user's card, transit with allocations, buy fee > amount); idempotency tests (same key same body → same response; different body → 422); optimistic-lock tests; voided deals hidden by default; authz matrix updated.

### [x] T2.5 Limits service
- Dep: T2.4, T2.1
- SQL aggregation of group usage (day/month windows in user tz, FOP mode forced `in`, ops counting per allocation, exclude voided/transit, `excludeDealId`). Wire into `/cards` (`usage`, `tone`) and into `warnings[]` of preview/create/update.
- AC: unit+integration tests covering: shared bank group across 2 cards, FOP separate, archived card still counted, mode in/out/both, month boundary & DST, edit-preview excluding the edited deal; single query per request for all cards (no N+1 — assert query count).

### [x] T2.6 Balances & capital
- Dep: T2.4
- §8.6 implementation; `GET /balances`, `PUT /balances/exchanges/{platform}`; wire `balance` into `/cards`.
- AC: tests prove: edits/voids of deals posted **before** the latest checkpoint don't change the balance; deals posted after do; expense rule uses `posted_at`; archived excluded from capital; frozen included.

### [x] T2.7 Warmup & expenses
- Dep: T2.3
- `GET /warmup`, `PUT /warmup/cells` (atomic, replace-per-(date,bank) semantics, `null` clears, preserves `posted_at` of an existing row), `PUT /warmup/notes/{date}`, `/expenses` CRUD.
- AC: atomicity test (one invalid cell → nothing written); idempotent re-PUT; balance and stats see changes; matrix updated.

### [x] T2.8 Planner
- Dep: T2.4
- `GET /plans?from&to` (cells + server-computed fact per §8.8), `PUT /plans/cells` (atomic; empty cell deletes).
- AC: fact respects mode & FOP rule & voided deals & user tz; bulk atomicity; matrix updated.

### [x] T2.9 Stats
- Dep: T2.4, T2.7, T2.1
- `GET /stats` with period shortcuts + `from/to` + `compare` (§8.7); SQL aggregation + `Decimal` finish. Optional `GET /stats/series` only if T4.0 demands it.
- AC: unit tests of formulas with hand-computed cases (incl. unclosed volume, no sells, warmup-only period → `net` negative, `net=null` when nothing); period boundary tests in `Europe/Kyiv`; `previous` window logic for `month` and rolling periods.

### [x] T2.10 Parity harness & demo seed JSON
- Dep: T2.5, T2.6, T2.8, T2.9 (and T2.11 for loading)
- `frontend/scripts/export-golden.ts`: builds several datasets (including `buildDemo()` and edge-case sets), runs the **old** `calc.ts` functions, writes `backend/tests/parity/golden.json` + the dataset inputs; also writes `backend/app/seed/demo.json` (from `buildDemo()`, with `number` fields stripped).
- Backend parity tests load datasets via the import service and compare outputs (6 dp). Document regeneration in `backend/tests/parity/README.md`.
- AC: parity tests green; datasets avoid §8.9 differences; any deliberate mismatch is listed with a reason in the README.

### [x] T2.11 Export & legacy import
- Dep: T2.3–T2.8
- `GET /export` (`zazor-export-v2`), `POST /import/legacy?dryRun&replace` per §12 incl. strict validation, id remapping, last4 derivation, `number` dropping, report with skipped items; wire `SEED_DEMO_DATA` in bootstrap (§6.3 step 3).
- AC: round-trip test (export → import into fresh user → identical stats/balances); malformed/oversized/hostile JSON rejected with 422/413; `replace` semantics transactional; demo seeding idempotent.

---

## Phase 3 — Admin

### [x] T3.1 Admin API
- Dep: T1.4, T2.9
- Endpoints in §9 (`/admin/*`): users list, deactivate/activate (revoke sessions; not self; not superadmin), user overview (aggregates only, audited), metrics (incl. `dbSizeBytes` via `pg_database_size(current_database())`, signups/day & deals/day for 30 d), audit list with filters.
- AC: authz matrix covers all admin routes (user → 403, anonymous → 401); invariants tested (cannot deactivate self/superadmin); overview never returns raw deals/card identifiers; audit events emitted.

---

## Phase 4 — Frontend

### [x] T4.0 Inventory of derived values (analysis only, no UI changes)
- Dep: T0.1
- Grep `frontend/src` for `useData(`, `calc` imports and `store` usage. Produce `docs/frontend-derived-values.md`: table *(page/component → value shown → current source in calc.ts/store → target endpoint/field)*. Flag anything not covered by §9 and add proposed endpoints to `DESIGN.md` §9/§16.
- AC: every `calc.ts` export and every store selector used by pages is mapped; list of gaps with proposed API additions reviewed in PR.

### [x] T4.1 API client & types
- Dep: T2.3 (schema stable), T4.0
- Add `openapi-typescript` + `openapi-fetch` + `@tanstack/react-query`. Script `npm run api:types` (reads `http://localhost:8000/api/v1/openapi.json` or a committed `backend/openapi.json`). Client with in-memory access token, single-flight refresh on 401, error mapping (problem+json → typed error), decimal-string → number boundary helpers, Vite `/api` proxy.
- AC: `tsc` strict passes; unit tests (vitest) for refresh single-flight and error mapping; CI step regenerates types and fails on diff.

### [x] T4.2 Auth UI & guards
- Dep: T4.1, T1.3
- Login/Register pages (Ukrainian), auth context (`me`, `permissions`), `useCan()`, gate in `App.tsx` (hash routing preserved), logout, session-expiry handling, cold-start banner (§11).
- AC: manual script in PR description (register → login → refresh by waiting/expiring token → logout); no tokens in `localStorage`/`sessionStorage` (assert in a test); keyboard-accessible forms.

### [x] T4.3 Data layer swap (foundation)
- Dep: T4.1, T4.2, T2.3
- Replace domain data in `store.ts` by Query hooks; keep `useUi`. Introduce `src/api/hooks/*`. Remove `persist` of domain data. Do this page by page behind the following tasks; this task creates hooks + removes the global persisted store only after T4.4–T4.8 are done (final cleanup in T4.10).
- AC: app compiles at every step; no page reads stale localStorage data.

### [x] T4.4 Cards page
- Dep: T4.3, T2.5, T2.6
- Use `/cards` (limits, usage, balances from server), limit-group edits, archive instead of delete when `409`, no full-number input (last4 only; keep the formatting UX for last4), balance setting via endpoint, ETag handling.
- AC: UI parity with before (visual diff reviewed), limit bars driven by server `usage/tone`.

### [x] T4.5 Deals & DealForm
- Dep: T4.3, T2.4
- Deals list via cursor pagination; DealForm uses `/deals/preview` (debounced) + `Idempotency-Key`; show server warnings; void/restore replaces delete/undo toast.
- AC: all validations come from the server (inline errors mapped from problem+json); no local fee/limit math remains in DealForm.

### [x] T4.6 Dashboard
- Dep: T4.3, T2.9, T2.6
- Use `/stats` (with `compare`), `/balances`; implement series endpoint if T4.0 flagged it.
- AC: numbers match the old app on the demo dataset (checked against parity fixtures).

### [x] T4.7 Planner & Warmup
- Dep: T4.3, T2.7, T2.8
- Optimistic cell edits + debounced bulk PUTs; client-side undo/redo via inverse operations (Ctrl+Z/Ctrl+Y preserved); range-fill and clear-range use bulk endpoints.
- AC: rapid edits never lose data (test with fake timers); failed flush shows a toast and rolls back the cell; undo/redo works across flushes.

### [x] T4.8 Settings page
- Dep: T4.3, T2.11
- Settings via API; Export; Import legacy with dry-run report then confirm (`replace` prompt); remove demo/reset buttons (§11).
- AC: importing a real old export works end-to-end on a fresh account.

### [x] T4.9 Admin UI
- Dep: T4.2, T3.1
- New `admin` page (hash route) visible only with `admin:*` permissions: users table (activate/deactivate), metrics cards (+ DB size vs 1 GB), audit log table with filters. Reuse existing `ui.tsx` components.
- AC: non-admin cannot see the nav item or load the route (guard + server 403); empty/loading/error states.

### [x] T4.10 Cleanup & hardening
- Dep: T4.4–T4.9
- Delete dead code (`calc.ts` parts replaced, old persist/migrations, demo.ts if unused by UI — keep the export script's own copy), remove `localStorage` domain data usage (UI prefs via `useStored` may stay), self-host Inter (`@fontsource/inter`) and drop Google Fonts links, update `frontend/README.md`.
- AC: `grep -rn "zazor-data-v1"` only in migration-notice code (if any); `tsc`, build, lint green; bundle size reported in PR; CSP in §10 works without Google entries.

---

## Phase 5 — Packaging & deployment

### [x] T5.1 Static serving, SPA fallback, security headers
- Dep: T0.2, T4.1
- Serve `/app/static` (configurable `STATIC_DIR`) with caching rules and SPA fallback (§10); middleware for security headers and request limits.
- AC: tests with a fake `static/` dir: `/` and `/#/cards` deep links serve `index.html`; `/api/v1/nope` → JSON 404; headers present; hashed asset caching header asserted.

### [ ] T5.2 Dockerfile & local smoke
- Dep: T5.1
- Multi-stage Dockerfile per §15; `docker compose` profile that runs app + Postgres; non-root; `.dockerignore`.
- AC: `docker build .` succeeds; container starts against compose DB, runs migrations, `/readyz` 200, can register/login via curl, SPA loads.
- Status: implemented (`Dockerfile`, `.dockerignore`, compose profile `app`); **not ticked** — `docker build` could not be run on the implementation machine (no Docker). Verify with `docker compose --profile app up --build`.

### [ ] T5.3 CI
- Dep: T5.2
- `.github/workflows/ci.yml`: jobs `backend` (uv, ruff, mypy, pytest with testcontainers), `frontend` (npm ci, tsc, vitest, build, API types up to date), `docker` (build only). Cache uv/npm. Required checks on `main`.
- AC: green on a PR; failing lint/type/test blocks; run time < ~8 min.
- Status: `.github/workflows/ci.yml` written (backend, frontend incl. type/OpenAPI drift checks, docker build); **not ticked** — needs a real PR run and required checks configured on `main`.

### [ ] T5.4 Render + Neon deployment & runbook
- Dep: T5.3
- `render.yaml` per §15; `docs/DEPLOY.md`: create Neon project (note pooled vs direct URLs), create Render service from Blueprint, set secrets (`SUPERADMIN_PASSWORD` generation advice), first login, rotating the password, verifying `/readyz`, cold-start expectations, backups (`pg_dump` command + `/export`), rollback, free-tier limit monitoring (admin metrics), Argon2 benchmark results from T1.2, how to disable registration (`REGISTRATION_ENABLED=false`).
- AC: a human follows `DEPLOY.md` from scratch and reaches a working HTTPS deployment; superadmin can log in; demo data visible; no secrets in repo (`git grep` for the password/URL).
- Status: `render.yaml` + full `docs/DEPLOY.md` runbook written; **not ticked** — AC requires a human deployment to Render/Neon and the Argon2 benchmark on Render.

---

## Phase 6 — Optional hardening backlog (do not start without owner approval)

- [ ] T6.1 Implement the deferred items behind the TODOs in §13 (email verification, TOTP for superadmin, rate limiting + lockout, password reset, invites).
- [ ] T6.2 Postgres RLS (`SET LOCAL app.user_id`, policies on all owner tables) as a second isolation layer + tests proving a forgotten `owner_id` filter cannot leak.
- [ ] T6.3 Playwright e2e smoke (register → add card → add deal → dashboard).
- [ ] T6.4 Automated nightly `pg_dump` to object storage (GitHub Actions cron).
- [ ] T6.5 Workspaces/sharing (introduces the first real need to reconsider ReBAC vs RBAC).
