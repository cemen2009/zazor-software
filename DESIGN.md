# ZAZOR — Backend Design (v1)

Status: approved for implementation. Audience: AI coding agent (and humans reviewing its work).
Read this file fully before touching code. Tasks live in `TASKS.md`; working rules in `AGENTS.md`.

---

## 0. Context

ZAZOR is a P2P (UAH/USDT) arbitrage tracker: deal journal, bank cards with limits, earnings dashboard,
daily/monthly planner, and "warmup" expense tracking.

**Today:** a React SPA (`frontend/`) with *no backend*. All data lives in `localStorage` (Zustand `persist`,
key `zazor-data-v1`, persist version 2). All business logic is in `frontend/src/lib/calc.ts`.

**Goal:** keep the SPA (UI, look & feel, Ukrainian copy), add a real multi-user backend:
REST API, authentication, RBAC, per-user data isolation, server-side business logic, free-tier deployment.

**This is a redesign of the server side, not a port of `calc.ts`.** `calc.ts` is a *reference oracle* for
parity tests (§14), not a template. Where this document intentionally differs from the old behavior it says so (§8.9).

### Goals
- Multi-user: any visitor can self-register (role `user`); one seeded `superadmin` monitors the system and is the demo user.
- Authoritative server: money math, limits, balances, stats computed on the server with `Decimal`/`NUMERIC`.
- Real authN (Argon2id, short-lived JWT + rotating refresh cookie) and RBAC (roles → permissions) + per-row ownership isolation.
- Deployable for **$0**: one Docker image on Render free + Neon free Postgres.
- Safe migration of existing localStorage data via a validated import endpoint.

### Non-goals (v1) — explicitly deferred, see §13
Email verification, 2FA/TOTP, password reset, invite flow, rate limiting/lockout, workspaces/sharing,
Redis, background jobs, exchange/bank API integrations, i18n of the API (errors are English; UI strings stay Ukrainian).

---

## 1. Decision summary

| Topic | Decision | Why / trade-off |
|---|---|---|
| Architecture | Modular monolith, one deployable | Free tier = 1 service. Modules are isolated enough to split later. |
| Serving | FastAPI serves API **and** the built SPA (same origin) | No CORS, `SameSite=Strict` cookies work, one deploy. Con: SPA also suffers cold starts. |
| DB | PostgreSQL (Neon free) | Free, real Postgres, same engine locally/CI. |
| ORM | SQLAlchemy 2.0 async + asyncpg + Alembic | Standard, typed, migration-friendly. |
| Auth | Email+password (Argon2id); access JWT 15 min (in memory); refresh token in `httpOnly` cookie, rotated, hashed in DB, reuse-detection | Avoids localStorage tokens (XSS), supports revocation. |
| AuthZ | **RBAC** (roles → permissions) **+ ownership scoping** (`owner_id`) | See §7. This is plain RBAC, **not** Zanzibar/ReBAC. No relationship graph, no sharing. |
| Tenancy | Per-user (`owner_id` on every data row). No workspaces. | YAGNI. Migration path: add `workspace_id` later. |
| Superadmin | Exactly one, seeded from env at startup; password from env secret | Simple, deployable without a shell. Weak vs brute force until rate-limit/2FA land → use a long random password. |
| Money | `NUMERIC`, `Decimal` in Python, **strings** in JSON | No float drift. |
| Time | `timestamptz` in UTC; day/month boundaries in the user's timezone (default `Europe/Kyiv`) computed **server-side** | Old code used browser-local time. |
| Balances | Derived: latest checkpoint + flows of deals *posted after* it | No ledger table (simpler); same semantics as old app, but explicit. |
| Deals | Never hard-deleted: `void` / `restore`; edits via `PATCH` with `If-Match` | Auditability. |
| API style | REST, `/api/v1`, camelCase JSON, RFC 9457 errors, cursor pagination, ETag/If-Match, Idempotency-Key | Keeps frontend types close to existing camelCase models. |
| Contracts | OpenAPI is the source of truth → generated TS types in the frontend | Prevents drift. CI verifies generated types are current. |
| Cache/queue | None. | Not needed at this scale. |

---

## 2. Repository layout (target)

```
ZAZOR/
├─ AGENTS.md
├─ DESIGN.md                    # this file (move into docs/ if preferred)
├─ TASKS.md
├─ Dockerfile                   # multi-stage: node build → python runtime
├─ render.yaml                  # Render Blueprint
├─ docker-compose.yml           # local Postgres only
├─ Makefile
├─ .github/workflows/ci.yml
├─ docs/
│  ├─ DEPLOY.md
│  └─ frontend-derived-values.md   # produced by task T4.0
├─ frontend/                    # React 19 + Vite + Tailwind 4
└─ backend/
   ├─ pyproject.toml            # uv-managed
   ├─ alembic.ini
   ├─ alembic/versions/
   ├─ app/
   │  ├─ main.py                # app factory, lifespan, routers, static mount
   │  ├─ config.py              # pydantic-settings
   │  ├─ db.py                  # engine/session, Neon quirks
   │  ├─ deps.py                # current_user, require(permission), db session
   │  ├─ errors.py              # problem+json handlers
   │  ├─ security.py            # hashing, JWT, token helpers
   │  ├─ bootstrap.py           # RBAC seed + superadmin + demo seed
   │  ├─ domain/                # PURE functions, no I/O: money.py, time.py, banks.py, fees.py, limits.py, stats.py
   │  └─ modules/
   │     ├─ auth/ users/ rbac/ audit/ settings/ cards/ deals/ balances/
   │     ├─ warmup/ plans/ stats/ imports/ admin/
   │     └─ <module>/{router.py,service.py,repo.py,schemas.py,models.py}
   └─ tests/{unit,integration,authz,parity}/
```

Layering rule: `router → service → repo → models`. Routers contain no business logic; services contain no SQL
(except through repos); `domain/` has no imports from FastAPI/SQLAlchemy.

---

## 3. Tech stack (pin exact versions in lockfiles at implementation time; use latest stable)

Backend: Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2 (async), asyncpg, Alembic, Pydantic v2 + pydantic-settings,
argon2-cffi, PyJWT, python-multipart (not needed unless forms), `uv`, ruff, mypy (strict), pytest,
pytest-asyncio, httpx, testcontainers[postgres], `tzdata` (IANA zones for `zoneinfo` on Windows and slim images — data only).
Frontend (additions only): `@tanstack/react-query`, `openapi-fetch`, `@fontsource/inter` (self-hosted font, T4.10); dev: `vitest`, `tsx` (parity script).
`openapi-typescript` lives in its own tool folder `frontend/tools/openapi` because it needs the TypeScript 5 JS API while the app builds with TypeScript 7. Keep React 19 / Vite / Tailwind 4 / Zustand
(Zustand remains for **UI** state only: toasts, modal open state, theme).
No other new runtime dependencies without a written justification in the PR.

---

## 4. Runtime & deployment architecture

```
Browser ──HTTPS──► Render free Web Service (Docker)
                     ├─ /api/v1/*   FastAPI
                     ├─ /healthz /readyz
                     └─ /*          static SPA (frontend/dist), SPA fallback → index.html
                              │ asyncpg (pooled endpoint)
                              ▼
                        Neon free Postgres
```

- **Single process, single worker** (`uvicorn`, no gunicorn). Free tier has limited CPU/RAM.
- **Cold starts are expected:** Render free spins down on inactivity; Neon scales to zero after ~5 min idle.
  The frontend must show a "server is waking up" state (§11). Backend: `pool_pre_ping=True`, connect timeout ≥ 15 s, small pool (size 3, overflow 2).
- **Two DB URLs:** `DATABASE_URL` = Neon **pooled** endpoint (app). `DATABASE_URL_DIRECT` = Neon **direct** endpoint (Alembic only).
- **asyncpg + PgBouncer (transaction mode) quirks:** disable prepared statement cache
  (`statement_cache_size=0`, and SQLAlchemy `prepared_statement_cache_size=0` via `connect_args`/URL; unique prepared statement names per SQLAlchemy asyncpg docs).
  asyncpg does not understand `sslmode=require`; translate `sslmode` in the URL into `ssl="require"` in `connect_args` inside `db.py`.
- **Migrations** run at container start: `alembic upgrade head` (direct URL) then `uvicorn`. Safe because there is exactly one instance.
- **Auto-deploy** on push to `main` only after CI passes (Render `autoDeployTrigger: checksPass`; verify field name against current Render Blueprint docs).
- Environment variables (all in `config.py`, documented in `.env.example`):

| Var | Required | Notes |
|---|---|---|
| `ENV` | yes | `local` \| `test` \| `prod` |
| `DATABASE_URL` | yes | pooled, `postgresql+asyncpg://…` |
| `DATABASE_URL_DIRECT` | prod | for Alembic; falls back to `DATABASE_URL` locally |
| `JWT_SECRET` | yes | ≥ 32 bytes; Render `generateValue: true` |
| `ACCESS_TTL_MIN` | no | default 15 |
| `REFRESH_TTL_DAYS` | no | default 14 |
| `COOKIE_SECURE` | no | default `true` when `ENV=prod` |
| `REGISTRATION_ENABLED` | no | default `true` (kill-switch against abuse of free-tier storage) |
| `SUPERADMIN_EMAIL` | prod | seeds/maintains the superadmin |
| `SUPERADMIN_PASSWORD` | prod | **secret**, set in Render dashboard (`sync: false`), never committed |
| `SEED_DEMO_DATA` | no | `true` → give superadmin the demo dataset if they have no data |
| `DEFAULT_TIMEZONE` | no | `Europe/Kyiv` |
| `LOG_LEVEL` | no | `INFO` |
| `STATIC_DIR` | no | built SPA to serve (default `/app/static`; skipped if it has no `index.html`) |

---

## 5. Data model

Conventions: snake_case; PK `id uuid default gen_random_uuid()`; all timestamps `timestamptz`;
enums as `text` + `CHECK` (painless migrations); money `numeric(18,2)` (UAH), price `numeric(18,6)`, USDT `numeric(28,10)`;
FKs `ON DELETE` explicit; Alembic naming convention for constraints/indexes; every data table has `owner_id uuid not null references users(id) on delete cascade`.

### 5.1 Identity & access
- `users`: `id, email citext unique not null, password_hash text not null, is_active bool default true, email_verified_at timestamptz null, display_name text null, timezone text default 'Europe/Kyiv', created_at, updated_at, last_login_at`
- `roles`: `id, name text unique` (`user`, `superadmin`)
- `permissions`: `id, code text unique` (see §7)
- `role_permissions`: `(role_id, permission_id)` PK
- `user_roles`: `(user_id, role_id)` PK
- `refresh_tokens`: `id, user_id, family_id uuid, token_hash text unique (sha256), created_at, expires_at, revoked_at null, replaced_by uuid null, user_agent text, ip inet null` — index `(family_id)`, `(user_id)`
- `audit_log`: `id bigserial, ts timestamptz default now(), actor_user_id uuid null, action text, target_type text null, target_id text null, ip inet null, user_agent text null, meta jsonb default '{}'` — index `(ts desc)`, `(actor_user_id, ts desc)`, `(action, ts desc)`

### 5.2 Domain (all with `owner_id`)
- `user_settings` (PK `owner_id`): `usdt_rate numeric(18,6) default 41.65, start_capital numeric(18,2) default 0, turnover_mode text check in ('in','out','both') default 'out', maker_pct numeric(8,4) default 0.08, taker_usdt numeric(18,8) default 0.07, platforms text[] default {'Binance','Bybit','OKX'}, theme text default 'light', updated_at`
- `limit_groups`: `id, owner_id, kind text check in ('bank','fop')`, `bank text` (canonical), `daily_limit, monthly_limit numeric(18,2)`, `daily_ops, monthly_ops int`, `warn_pct int default 70`, `version int default 1`, timestamps.
  - Unique `(owner_id, bank) WHERE kind='bank'`. A FOP account has its **own** group (`kind='fop'`, one card).
  - **Replaces the old denormalized per-card limit copy + sync code.** Limits live only here.
- `cards`: `id, owner_id, limit_group_id fk, bank text, nickname text, last4 char(4), is_fop bool, status text check in ('active','paused','blocked','archived'), block_reason text, frozen_amount numeric(18,2) default 0, frozen_reason text, max_single numeric(18,2) null, default_fee_pct numeric(8,4) default 0, default_fee_fixed numeric(18,2) default 0, notes text, version int default 1, created_at, updated_at`
  - **Full card number/IBAN is NOT stored. Ever.** Only `last4`. (Legacy import drops it.)
  - Unique `(owner_id, bank, last4, is_fop)` is *not* required (user may legitimately have duplicates); do not add it.
- `balance_checkpoints` (append-only): `id, owner_id, subject_type text check in ('card','exchange'), card_id uuid null, platform text null, amount numeric(28,10), as_of timestamptz default now(), created_at`
  - `CHECK` exactly one of `card_id` / `platform` is set according to `subject_type`.
  - Card amount in UAH; exchange amount in USDT. Latest by `as_of` wins.
- `deals`: `id, owner_id, ts timestamptz, platform text, direction text check in ('sell','buy'), uah_amount numeric(18,2) > 0, price numeric(18,6) > 0, ex_fee_mode text check in ('none','maker','taker','custom'), ex_fee_custom numeric(18,8) default 0, ex_fee_custom_unit text check in ('pct','usdt') default 'pct', ex_fee_usdt numeric(28,10) default 0 (snapshot computed at save), settlement text check in ('cards','transit'), counterparty text, memo text, status text check in ('active','void') default 'active', voided_at null, posted_at timestamptz default now() **(immutable)**, idempotency_key text null, version int default 1, created_at, updated_at`
  - Unique `(owner_id, idempotency_key) WHERE idempotency_key IS NOT NULL`. Index `(owner_id, ts desc) WHERE status='active'`, `(owner_id, posted_at)`.
- `deal_allocations`: `id, deal_id fk on delete cascade, owner_id, card_id fk (restrict), amount numeric(18,2) > 0, fee numeric(18,2) >= 0` — index `(card_id)`, `(deal_id)`.
- `expenses` (warmup spend): `id, owner_id, date date, bank text, card_id uuid null, category text check in ('retail','utility','topup','other'), amount numeric(18,2) >= 0, note text, posted_at timestamptz default now() (immutable after create), created_at, updated_at` — index `(owner_id, date)`.
- `warm_notes`: PK `(owner_id, date)`, `note text`.
- `plans`: PK `(owner_id, date, card_id)`, `amount numeric(18,2), comment text null, done bool default false`.

### 5.3 Referential rules
- A card with any `deal_allocations` cannot be hard-deleted → `409`; client should `archive` instead. A card with no deals/expenses may be deleted (its plans cascade).
- Deleting a user cascades everything (needed for GDPR-style removal later); no API for it in v1.

---

## 6. Authentication

### 6.1 Endpoints (`/api/v1/auth`)
| Method & path | Auth | Behavior |
|---|---|---|
| `POST /register` | none | Gate: `REGISTRATION_ENABLED`. Body `{email, password, displayName?}`. Creates `user` role account, `is_active=true`, `email_verified_at=NULL`. Returns same payload as login. `409` if email exists **or equals `SUPERADMIN_EMAIL`**. |
| `POST /login` | none | Body `{email, password}`. Generic `401` on any failure (unknown email, wrong password, inactive). Always run a hash verification (dummy hash when user missing) to equalize timing. Updates `last_login_at`. |
| `POST /refresh` | refresh cookie | Rotates refresh token. If a **revoked** token is presented → revoke the whole family, audit `auth.refresh_reuse_detected`, `401`. |
| `POST /logout` | refresh cookie | Revokes the family, clears cookie. Idempotent. |
| `GET /me` | access JWT | `{id,email,displayName,timezone,roles[],permissions[]}` |
| `POST /change-password` | access JWT | `{currentPassword,newPassword}`; revokes all *other* sessions. |

Login/register/refresh response body: `{accessToken, tokenType:"bearer", expiresIn, user:{…me}}`. Refresh token is only ever in the cookie.

### 6.2 Details
- Password: min 10, max 128 chars; reject if equal to email; (optional) small common-password blocklist. Normalize email (`strip().lower()`).
- Hash: **Argon2id** via `argon2-cffi` (`PasswordHasher`). Run hashing/verification in a thread pool (`run_in_threadpool`) — never block the event loop.
  **Benchmark on the Render free instance** and tune `time_cost`/`memory_cost` so one hash ≈ 200–500 ms (CPU is scarce). Use `check_needs_rehash` on login.
- Access JWT (HS256): claims `sub`, `iat`, `exp`, `jti`. **No roles/permissions inside** — load user+permissions per request with one query (so role/active changes apply immediately).
- Refresh cookie: name `zazor_rt`, `HttpOnly`, `Secure` (prod), `SameSite=Strict`, `Path=/api/v1/auth`, `Max-Age=REFRESH_TTL`. Token = 32 random bytes urlsafe; DB stores `sha256(token)`.
- Same-origin deployment ⇒ no CORS middleware. Dev uses Vite proxy.
- Inactive user (`is_active=false`): login `401`, existing access tokens rejected by `current_user`, refresh family revoked on deactivation.

### 6.3 Superadmin bootstrap (`bootstrap.py`, called from app lifespan)
1. Idempotently seed `roles`, `permissions`, `role_permissions` (§7). Source of truth = a Python catalog; upsert, never delete unknown rows silently.
2. If `SUPERADMIN_EMAIL` and `SUPERADMIN_PASSWORD` are set:
   - create the user if missing (role `superadmin`, `email_verified_at=now()`);
   - if exists and `verify(hash, env_password)` fails → **re-hash and store** (env is the source of truth), revoke all refresh tokens, audit `superadmin.password_rotated`;
   - guarantee the role assignment (re-add if missing).
   If unset: log a WARNING in `local/test`, **fail startup** in `prod`.
3. If `SEED_DEMO_DATA=true` and the superadmin has zero cards and zero deals → import the demo dataset (reuse the legacy import service, §12, with `backend/app/seed/demo.json`).
4. Must be safe if executed twice concurrently (use `INSERT … ON CONFLICT` / advisory lock).

Operational guidance (put in `docs/DEPLOY.md`): set `SUPERADMIN_PASSWORD` as a secret env var in the Render dashboard;
generate with `python -c "import secrets; print(secrets.token_urlsafe(24))"`; rotate by changing the env var and redeploying.

---

## 7. Authorization

### 7.1 Model: RBAC + ownership (NOT Zanzibar)
- **Role → permission** mapping is stored in DB (`roles`, `permissions`, `role_permissions`, `user_roles`). Permission strings like `deals:write` are RBAC permissions, not relationship tuples.
- **Ownership scoping:** every domain query is filtered by `owner_id = current_user.id`. Another user's object ⇒ **404** (not 403) to avoid existence leaks.
- Zanzibar/ReBAC (relationship graph, sharing, hierarchies) is out of scope. Revisit only if sharing/team features appear.

### 7.2 Permission catalog (v1)
User-level (granted to `user` **and** `superadmin`, because the superadmin is also the demo user):
`cards:read cards:write deals:read deals:write warmup:read warmup:write plans:read plans:write settings:read settings:write stats:read data:export data:import`

Admin-level (granted to `superadmin` only):
`admin:users:read admin:users:write admin:metrics:read admin:audit:read admin:data:read_any`

### 7.3 Enforcement
- `deps.require("deals:write")` → FastAPI dependency returning the `CurrentUser(id, email, roles, permissions, timezone)`; `403` problem+json if missing permission, `401` if unauthenticated.
- **Repositories never expose a method that lacks an `owner_id` parameter** for owner-scoped tables (enforced by code review + the authz test matrix).
- `/api/v1/admin/*` is the **only** place that may read across owners, and it is **read-only for other users' domain data** (`admin:data:read_any` returns aggregates/overviews, no mutation, no impersonation).
- Hard invariants (tested): the superadmin cannot be deactivated or demoted through the API; no endpoint can grant roles in v1; `register` can never produce a `superadmin`.
- Optional defense-in-depth (task T6.2): Postgres RLS using `SET LOCAL app.user_id`.

### 7.4 Authz test matrix (mandatory)
A parametrized test enumerates **every route** from the OpenAPI schema and asserts the expected status for actors
`anonymous`, `user_A`, `user_B (accessing A's object ids)`, `superadmin`. A new route without a matrix entry fails CI.

---

## 8. Domain rules (authoritative spec)

### 8.1 Money, rounding, serialization
- All money in `Decimal`. UAH quantized to 2 dp with `ROUND_HALF_UP` **only when persisted/serialized**; intermediate math is unrounded.
- JSON: money/quantities as **strings** (`"30000.00"`, `"719.5030"`); the frontend API layer parses to `number` at the edge for display.
- Never use `float` in `domain/` or services.

### 8.2 Time
- Persist UTC. A user's "day" = `[00:00, 24:00)` in `users.timezone`; "month" likewise. Compute with `AT TIME ZONE` in SQL or `zoneinfo` in Python.
- `plans.date`, `expenses.date`, `warm_notes.date` are plain `date` in the user's timezone.

### 8.3 Deal derived values (computed server-side, returned on every deal)
```
qty_usdt   = uah_amount / price                                  (0 if price<=0)
ex_fee     = none→0 ; maker→qty*maker_pct/100 ; taker→(qty>0 ? taker_usdt : 0)
             custom→ unit=pct ? qty*custom/100 : custom
bank_fees  = settlement=='cards' ? Σ allocations.fee : 0
usdt_net   = sell ? qty+ex_fee : qty-ex_fee
uah_net    = sell ? uah-bank_fees : uah+bank_fees
real_price = usdt_net>0 ? uah_net/usdt_net : 0
```
`ex_fee_usdt` is computed from the user's settings **at save time** and stored (snapshot); later settings changes don't rewrite history.

### 8.4 Deal validation (mirrors the UI; server is authoritative)
- `uah_amount > 0`, `price > 0`, valid `ts`.
- `direction='buy'` ⇒ `usdt_net > 0` (exchange fee must not exceed the amount).
- `settlement='cards'` ⇒ ≥ 1 allocation; each `card_id` belongs to the owner and is not `archived` (paused/blocked allowed); each `amount>0`, `fee>=0`;
  **`Σ allocations.amount == uah_amount`** at 2 dp (UI tolerance is 0.009 ≈ equality at 2 dp).
- `settlement='transit'` ⇒ no allocations.
- Limit overruns are **warnings, never errors** (same as the UI).

### 8.5 Limit groups & usage
- A group = all non-FOP cards of one bank (including archived — money still flowed through them) **or** a single FOP account.
- Usage over a window `[from,to)` (by `deals.ts`, only `status='active'`, `settlement='cards'`):
  - `ops` = number of allocation rows in the group (**both directions count**).
  - `turnover` = Σ `allocation.amount` for deals whose direction counts under the mode.
  - mode = `user_settings.turnover_mode` for bank groups; **forced `'in'` for FOP groups**.
  - `counts(direction, mode)`: `both` → always; `in` → sell only; `out` → buy only.
- Windows: current day and current month (user tz) relative to the evaluated deal's `ts` (for deal preview) or `now()` (for cards list).
- Tone per metric: `limit==0 → none`; `used/limit*100 > 100 → neg`; `>= warn_pct → warn`; else `pos`. Overall tone = worst.
- Deal preview/create/update responses include `warnings[]`:
  `{code: 'LIMIT_DAILY_TURNOVER'|'LIMIT_MONTHLY_TURNOVER'|'LIMIT_DAILY_OPS'|'LIMIT_MONTHLY_OPS', limitGroupId, used, limit, pct, tone}`.
  When excluding a deal being edited, pass its id to usage calc.

### 8.6 Balances
- **Card balance** = latest card checkpoint amount (0 at `card.created_at` if none)
  `+ Σ flow(deal, card)` over active deals with `posted_at > checkpoint.as_of`
  `− Σ expenses.amount` where `expenses.card_id = card` and `expenses.posted_at > checkpoint.as_of`.
  `flow`: per allocation on that card: sell → `+(amount − fee)`; buy → `−(amount + fee)`; transit deals → 0.
- **Exchange balance (per platform, USDT)** = latest platform checkpoint (0 if none)
  `+ Σ` over active deals on that platform with `posted_at > as_of`: sell → `−usdt_net`; buy → `+usdt_net`.
- **Capital** = Σ card balances (non-archived) + Σ `frozen_amount` (non-archived) + (Σ exchange USDT × `usdt_rate`).
- Setting a balance (`PUT …/balance`) appends a checkpoint with `as_of = now()`.
- Rationale for `posted_at`: the user reconciles against the real bank balance; everything entered *before* that moment is already reflected in it. Editing/voiding a deal that was posted before the latest checkpoint must **not** change the balance.

### 8.7 Stats for a period `[from,to)` (by `deals.ts`; expenses by `expenses.date`)
```
per direction: qty=Σ qty_usdt, uah=Σ uah_amount, ex=Σ ex_fee_usdt, bank=Σ bank_fees, count
avg_sell = sell_uah/sell_qty ; avg_buy = buy_uah/buy_qty            (0 if qty=0)
spread = (avg_sell>0 && avg_buy>0) ? avg_sell-avg_buy : 0 ; spread_pct = spread/avg_buy*100
matched = min(sell_qty, buy_qty)
conv    = avg_buy || avg_sell || usdt_rate || 1
gross        = matched>0 ? matched*spread/avg_buy : 0
exch_fees    = matched>0 ? sell_ex*matched/sell_qty + buy_ex*matched/buy_qty : 0
bank_fees_usdt = matched>0 ? (sell_bank*matched/sell_qty + buy_bank*matched/buy_qty)/conv : 0
warm_uah = Σ expenses.amount in period ; warm_usdt = warm_uah/conv
net      = (matched>0 || warm_uah>0) ? gross - exch_fees - bank_fees_usdt - warm_usdt : null
net_uah  = net==null ? null : net*conv
turnover_uah = sell_uah+buy_uah ; turnover_usdt = sell_qty+buy_qty
total_fees_uah = sell_bank+buy_bank+(sell_ex+buy_ex)*conv
```
Unclosed volume (|sell_qty − buy_qty|) does not contribute to profit. Aggregate in SQL (`SUM(uah_amount/price)` etc.), finish in Python `Decimal`.
Periods: `today | yesterday | 7d | 30d | month | all` or explicit `from`/`to` dates. `compare=true` additionally returns `previous`:
for non-month periods the same-length window immediately before; for `month`, the previous calendar month truncated to the same elapsed days (never past that month's end).
`GET /stats/series?from&to` returns the same block per local day (max 400 days).

### 8.8 Planner & warmup
- `plans`: one cell per `(date, card)`: `{amount, comment?, done?}`; a cell with `amount=0` and no comment is deleted.
- Planner **fact** per `(date, card)` = Σ allocation amounts where `counts(direction, FOP? 'in' : mode)`, by deal `ts` date (user tz). Server returns it next to plan cells.
- "Remaining" (monthly limit − used) is derived client-side from `limitGroup.usage` returned by `GET /cards`.
- Warmup cells are per `(date, bank)`: setting a cell replaces **all** expenses for that bank/day with one row (amount `null` clears). Warmup spend is a deduction in stats (§8.7) and from the card balance (§8.6).

### 8.9 Intentional differences from the old app (do not "fix" back)
1. Decimal/NUMERIC instead of float; money as strings in JSON.
2. Day/month boundaries in user timezone on the server (old: browser local).
3. Limits stored once per group (`limit_groups`), not copied per card.
4. Deals are voided, not deleted; balances ignore voided deals.
5. Expense effect on balances uses `posted_at > checkpoint.as_of` (old: `date >= checkpoint day`) — consistent with deals.
6. Cards with deal history cannot be hard-deleted (archive instead).
7. Full card/IBAN numbers are not stored.
8. Server enforces validations (§8.4) and returns warnings; the UI no longer needs `calc.ts`.

---

## 9. API specification (`/api/v1`)

Conventions: JSON camelCase; `Authorization: Bearer <accessToken>`; errors are RFC 9457 `application/problem+json`
`{type,title,status,detail,code,errors?:[{field,message}]}`; lists use cursor pagination `?limit=50&cursor=…` → `{items,nextCursor}`;
mutable resources (`deal`, `card`, `limitGroup`) expose `version` and `ETag`; `PATCH`/`DELETE` require `If-Match` (`428` if absent, `412` on mismatch).
`POST /deals` accepts `Idempotency-Key` (same key + same body ⇒ same response; same key + different body ⇒ `422 idempotency_key_reuse`).

| Method & path | Permission | Notes |
|---|---|---|
| `GET /healthz` (no prefix) / `GET /readyz` | none | readyz does `SELECT 1` |
| `…/auth/*` | see §6 | |
| `GET /settings` `PUT /settings` | `settings:read/write` | `usdtRate,startCapital,turnoverMode,makerPct,takerUsdt,platforms,theme` |
| `GET /cards?includeArchived` | `cards:read` | each card embeds `limitGroup` + `usage{day,month,tones{dayTurnover,monthTurnover,dayOps,monthOps}}` + `balance` + `tone` |
| `POST /cards` | `cards:write` | body includes limits (creates/joins `limit_group`) and `initialBalance` (creates checkpoint) |
| `GET /cards/{id}` `PATCH /cards/{id}` `DELETE /cards/{id}` | read/write | delete → `409` if has allocations |
| `PUT /cards/{id}/balance` | `cards:write` | `{amount}` → new checkpoint |
| `PATCH /limit-groups/{id}` | `cards:write` | `dailyLimit,monthlyLimit,dailyOps,monthlyOps,warnPct` |
| `GET /deals` | `deals:read` | filters: `period` (or `from,to`), `platform,direction,settlement,cardId,q,includeVoided`; cursor by `(ts desc,id)`; `summary{count,sellCount,buyCount,uah,usdt,bankFees}` over the whole filtered set (§16.1) |
| `POST /deals` | `deals:write` | returns deal + derived fields + `warnings[]` |
| `POST /deals/preview` | `deals:read` | dry-run: derived fields + `warnings[]` + usage-after; **no write**; accepts optional `excludeDealId` |
| `GET /deals/{id}` `PATCH /deals/{id}` | read/write | |
| `POST /deals/{id}/void` `POST /deals/{id}/restore` | `deals:write` | |
| `GET /balances` | `cards:read` | capital summary: per card, per exchange (non-zero), totals, `usdtRate`, `startCapital` |
| `PUT /balances/exchanges/{platform}` | `settings:write` | `{usdt}` → checkpoint; returns the summary |
| `GET /warmup?from&to` | `warmup:read` | expenses + notes |
| `PUT /warmup/cells` | `warmup:write` | atomic list `[{date,bank,amount\|null,category?,note?,cardId?}]` |
| `PUT /warmup/notes/{date}` | `warmup:write` | `{note}` |
| `GET /expenses?from&to` `POST /expenses` `DELETE /expenses/{id}` | `warmup:*` | generic CRUD (kept for existing UI flows) |
| `GET /plans?from&to` | `plans:read` | `{cells,fact,groupUsage}`; `groupUsage` = limit-group usage over the calendar month of `from` |
| `PUT /plans/cells` | `plans:write` | atomic `[{date,cardId,cell\|null}]` → `204` |
| `GET /stats?period\|from&to&compare` | `stats:read` | §8.7 |
| `GET /stats/series?from&to` | `stats:read` | per-day blocks for the dashboard chart (§16.2) |
| `GET /export` | `data:export` | full JSON of the user's data (new versioned format `zazor-export-v2`) |
| `POST /import/legacy?dryRun&replace` | `data:import` | §12; also accepts a `zazor-export-v2` file and the raw persisted blob `{state,version}` |
| `GET /admin/users` | `admin:users:read` | list + counts + last login |
| `PATCH /admin/users/{id}` | `admin:users:write` | `{isActive}`; not self, not superadmin; revoke sessions on deactivate |
| `GET /admin/users/{id}/overview` | `admin:data:read_any` | read-only aggregates; audited |
| `GET /admin/metrics` | `admin:metrics:read` | totals, signups/day (30 d), deals/day (30 d), `dbSizeBytes` (free tier is 1 GB) |
| `GET /admin/audit` | `admin:audit:read` | filters: actor, action, from, to |

Any additional endpoint discovered in task T4.0 (frontend derived-value inventory) follows the same conventions and gets a row here and in the authz matrix.

---

## 10. Cross-cutting

- **Audit events** (same DB transaction as the action): `auth.register`, `auth.login.success`, `auth.login.failure`, `auth.logout`, `auth.refresh_reuse_detected`, `auth.password_changed`,
  `superadmin.password_rotated`, `deal.create|update|void|restore`, `card.create|update|delete|archive`, `import.legacy`, `admin.user_deactivated|activated`, `admin.user_overview_viewed`.
  Never log passwords/tokens. Login failures log the attempted email hash/trimmed, not the password.
- **Logging:** JSON logs to stdout, request id middleware (`X-Request-ID`), no PII beyond email/user id.
- **Security headers** (middleware, `app/web.py`): `Content-Security-Policy` (`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'` — fonts are self-hosted since T4.10), `Strict-Transport-Security` (prod), `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, `Permissions-Policy` minimal. Unknown `/api/*` and other HTTP errors are problem+json.
- **Static serving:** hashed assets `Cache-Control: public, max-age=31536000, immutable`; `index.html` `no-cache`; unknown non-`/api` paths → `index.html`; unknown `/api/*` → JSON `404`.
- **Pagination/limits:** request body ≤ 5 MB (import) / 256 KB elsewhere; list `limit` ≤ 200.
- **Concurrency:** optimistic locking via `version`; bulk cell endpoints are last-write-wins per cell (documented).

---

## 11. Frontend changes (keep UI, replace the data layer)

- **Remove** `zustand/persist` for domain data and **delete the data parts of `store.ts`**; keep a small Zustand `useUi` (toasts, dealForm modal) and `settings.theme` applied from `/settings`.
- **Typed client:** `openapi-typescript` generates `frontend/src/api/schema.d.ts` from the backend OpenAPI; `openapi-fetch` client wraps: in-memory access token, attach header, on `401` do **single-flight** `POST /auth/refresh` then retry once, else go to login.
- **Server state:** TanStack Query hooks per resource (`useCards`, `useDeals`, `useStats`, …) with sensible invalidation after mutations.
- **Auth UI:** login + register pages (Ukrainian copy, existing design tokens), auth gate in `App.tsx`, `useCan(permission)` helper, admin nav item only if `admin:*` present.
- **Cold-start UX:** if the first request takes > 3 s show a non-blocking banner "Сервер прокидається, зачекайте до ~30 с…"; retry network errors with backoff for idempotent GETs.
- **DealForm** uses `POST /deals/preview` (debounced ~250 ms) for derived values and limit warnings; sends an `Idempotency-Key` (uuid generated per form open) on create.
- **Planner / Warmup:** edit cells optimistically in the Query cache, debounce-flush to bulk `PUT` endpoints. Undo/redo (existing UX) is kept **client-side** by recording inverse bulk operations; it only needs to cover plan & warmup (as before) and may be reset on reload.
- **Settings page:** "Export" → `GET /export`; "Import" → upload old localStorage JSON to `/import/legacy` (dry-run summary first, then confirm); remove "demo data" button (replaced by seeded superadmin demo) and "delete all data" must call a server endpoint or be removed (decision in T4.8: remove).
- `calc.ts`: delete everything the server now owns; keep only pure display helpers actually still needed (e.g. formatting). Track remaining usages in `docs/frontend-derived-values.md`.
- Vite dev server keeps port **5180** (`strictPort`) and proxies `/api` → `http://localhost:8000`.
- Money/quantity fields from the API are strings: parse in the API layer (one `toNumber` boundary), do not sprinkle `Number()` through components.

---

## 12. Legacy import (`POST /import/legacy`)

Input: the JSON produced by the old "Export (JSON)" (`DataState`: `cards, deals, expenses, plans, warmNotes, settings`; tolerate missing keys and `createdAt`-less deals).
Strict pydantic validation (reject unknown shapes with `422` + field errors); max 5 MB.

Mapping:
- New UUIDs for all entities; keep an old→new id map (also remap `plans` keys `date|cardId` and allocation `cardId`).
- `cards`: drop `number` (derive `last4` if missing); build/join `limit_groups` (bank cards by canonical bank; FOP → own group; limits from the first non-archived card of the group); `balanceBase/balanceSetAt` → card checkpoint; `frozen/frozenReason` → `frozen_amount/frozen_reason`.
- `deals`: `createdAt ?? ts` → `posted_at`; recompute `ex_fee_usdt` **from the stored `exFee`** (do not recompute from current settings); validate allocations sum (log & skip-with-report invalid deals, never silently alter amounts).
- `settings.exchangeBalances` → exchange checkpoints; remaining settings → `user_settings`.
- `expenses`, `plans`, `warmNotes` → direct. Legacy expenses have no entry time: `posted_at` = end of the expense's local day (capped at import time), which reproduces the old "date ≥ checkpoint day" balance rule for imported data.
- A `zazor-export-v2` file (from `GET /export`) is imported 1:1 (voided deals, checkpoint history and limit groups included) — this gives a lossless export → import round trip.
- `canonicalBank` normalization applied (port `frontend/src/lib/banks.ts` alias logic to `domain/banks.py` with tests).
- Behavior: `dryRun=true` returns a report `{cards, deals, expenses, plans, skipped:[{entity,id,reason}]}` without writing. If the user already has data, require `replace=true` (deletes the user's existing domain data in the same transaction). Everything in one transaction; audit `import.legacy`.
- The same service seeds the demo dataset for the superadmin (`SEED_DEMO_DATA`), using a JSON generated from `buildDemo()` (task T2.10).

---

## 13. Deferred features — REQUIRED TODO comments

Implement the **simplified** behavior now and leave these exact comments (so they are greppable: `grep -rn "TODO(auth)\|TODO(security)"`):

1. `backend/app/modules/auth/service.py`, in `register()`:
   `# TODO(auth): add email verification (send verification token, set email_verified_at, restrict unverified accounts)`
2. `backend/app/bootstrap.py` (superadmin creation) **and** `backend/app/modules/auth/service.py` (`login()`):
   `# TODO(auth): extend authentication — TOTP 2FA (pyotp) mandatory for superadmin, password reset flow, invite-only onboarding, credential policy hardening`
3. `backend/app/modules/auth/router.py`, on `login` and `register` handlers:
   `# TODO(security): add rate limiting and account lockout for login/register (e.g. slowapi or Postgres-backed counters)`
4. `backend/app/modules/rbac/` (role-assignment area; no endpoint exists in v1):
   `# TODO(auth): role management API (assign/revoke roles) intentionally not exposed in v1`

Known risk accepted by the owner until these are done: open registration + a single static superadmin password + no rate limiting ⇒ brute-force exposure.
Mitigations already in the design: long random `SUPERADMIN_PASSWORD`, Argon2id cost, `REGISTRATION_ENABLED` kill-switch, audit log of failures.

---

## 14. Testing strategy (Definition of Done includes these)

- **Unit** (`tests/unit`): all `domain/*` pure functions with table-driven cases, incl. edge cases (zero qty, FOP mode, month boundaries, DST transitions in `Europe/Kyiv`).
- **Integration** (`tests/integration`): real Postgres via testcontainers (match Neon's major version; without Docker set `TEST_DATABASE_URL` to an empty disposable database), migrations applied once per session, each test in a rolled-back transaction or truncated schema. Cover every service happy path + failure path.
- **Authz matrix** (`tests/authz`): §7.4. Includes cross-tenant access attempts and the superadmin invariants.
- **Auth flow tests:** register→login→refresh→rotation→reuse detection→logout; password change revokes sessions; inactive user rejected; superadmin bootstrap idempotency & password rotation; registration cannot take `SUPERADMIN_EMAIL`.
- **Parity tests** (`tests/parity`): a Node script (`frontend/scripts/export-golden.ts`, run with `tsx`/`vite-node`) feeds `buildDemo()`-style datasets through the **old** `calc.ts` (`computeStats`, `cardUsage`/`groupLimits`, `cardBalance`, `exchangeBalance`, `capital`, `factByCardDay`, `realPrice`) and writes `backend/tests/parity/golden.json`.
  Backend tests load the same dataset via the import service and assert equal results (Decimal compared at 6 dp). Datasets must avoid the intentional differences in §8.9 (fixed timezone = the test machine's, no voids, no post-checkpoint edits). Golden files are committed; regeneration is a documented command.
- pytest-asyncio: set `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "session"` and `asyncio_default_test_loop_scope = "session"` to avoid event-loop scope errors with a session-scoped engine/container.
- Quality gates: `ruff check`, `ruff format --check`, `mypy --strict`, `pytest` (coverage ≥ 85 % on `app/domain` and `app/modules/*/service.py`), frontend `tsc -p . && vite build`, generated API types up to date (CI regenerates and `git diff --exit-code`).

---

## 15. Deployment artifacts

### Dockerfile (multi-stage, sketch)
1. `node:22-slim` (glibc: the TypeScript 7 native compiler has no musl build): `WORKDIR /fe`, copy `frontend/`, `npm ci`, `npm run build` → `/fe/dist`.
2. `python:3.12-slim`: install `uv`, `uv sync --frozen --no-dev` for `backend/`, copy `backend/` and `/fe/dist` → `/app/static`; non-root user; `ENV PORT=10000`;
   `CMD ["sh","-c","alembic upgrade head && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]`.
   Alembic uses `DATABASE_URL_DIRECT`; the app uses `DATABASE_URL`.

### `render.yaml` (sketch — verify field names against current Render Blueprint docs)
```yaml
services:
  - type: web
    name: zazor
    runtime: docker
    plan: free
    healthCheckPath: /healthz
    autoDeployTrigger: checksPass
    envVars:
      - { key: ENV, value: prod }
      - { key: JWT_SECRET, generateValue: true }
      - { key: DATABASE_URL, sync: false }
      - { key: DATABASE_URL_DIRECT, sync: false }
      - { key: SUPERADMIN_EMAIL, sync: false }
      - { key: SUPERADMIN_PASSWORD, sync: false }
      - { key: SEED_DEMO_DATA, value: "true" }
      - { key: REGISTRATION_ENABLED, value: "true" }
```

### Free-tier realities (document in `docs/DEPLOY.md`)
- Neon free: 1 GB storage per project and a monthly compute allowance with scale-to-zero (~5 min idle); verify current limits at neon.com/pricing.
  Admin metrics expose DB size so it can be monitored.
- Render free web service sleeps when idle ⇒ first request is slow; expect tens of seconds. Do **not** rely on in-memory state.
- Backups: Neon free has limited history — provide a documented manual `pg_dump` command using `DATABASE_URL_DIRECT`, and users have `GET /export`.
- Rollback: redeploy previous commit in Render; migrations must be backward-compatible for one release (expand → migrate → contract).

---

## 16. Open questions (agent: do not block; use the stated default, note it in the PR)

1. Deals page may compute totals/filters from the full list today → default: server returns a `summary` block (count, Σuah, Σusdt) for the *filtered* set on `GET /deals`; implement only if T4.0 shows the UI needs it.
2. Dashboard charts (if any) need series data → default: add `GET /stats/series?from&to&bucket=day` returning per-day net/turnover.
3. "Delete all data" button → default: remove from UI (use import `replace=true` or support request).
