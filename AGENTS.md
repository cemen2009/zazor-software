# AGENTS.md — ZAZOR

Rules for AI coding agents (VS Code agent mode, Copilot, Cline, Claude Code, etc.) working in this repository.

## Read first
1. `DESIGN.md` — architecture, data model, domain rules, API. Authoritative.
2. `TASKS.md` — ordered work items with acceptance criteria. Work **top to bottom**; tick a task only when **all** its AC pass.
3. If `DESIGN.md` and the existing code disagree, `DESIGN.md` wins for the **backend**; the existing frontend wins for **UI/UX and Ukrainian copy**.

## Workflow
- One task per branch/PR: `feat/T2.4-deals`. Conventional Commits (`feat:`, `fix:`, `test:`, `chore:`, `docs:`).
- Before coding a task: restate its AC, list files you will touch. After coding: run the quality gates below and paste results in the PR description.
- Do not start a task whose **Dep** is unchecked. Do not do "while I'm here" refactors outside the task.
- If something is ambiguous, check `DESIGN.md` §16 (defaults). Otherwise stop and ask; never invent business rules.
- Update `DESIGN.md` in the same PR if you change a contract (schema, endpoint, rule). Update `.env.example` for any new env var.

## Quality gates (must be green before marking a task done)
```
# backend
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy --strict app && uv run pytest
# frontend
cd frontend && npx tsc -p . && npm run build && npx vitest run   # vitest once T4.1 exists
```

## Backend conventions
- Python 3.12+, fully typed (`mypy --strict`), `async` end-to-end, SQLAlchemy 2.0 style (`select()`, no legacy `Query`).
- Layering: `router → service → repo → models`. `domain/` is pure (no FastAPI/SQLAlchemy/I-O imports).
- **Money = `Decimal`/`NUMERIC`. Never `float`.** JSON money = strings. Round only at persistence/serialization.
- **Every owner-scoped repo function takes `owner_id` explicitly.** Other users' objects → `404`, never `403`.
- Every new route: add `require("<permission>")` and an entry in the authz test matrix, or CI fails.
- Errors: RFC 9457 problem+json via `AppError` subclasses. No bare `HTTPException` in services.
- Migrations: Alembic only, never edit an applied migration; must be backward compatible for one release.
- Never log or return passwords, tokens, hashes, full card numbers.
- Secrets only via env vars. Never commit `.env`, passwords, DB URLs.
- DB quirks for Neon pooled endpoint (asyncpg): statement cache disabled; translate `sslmode` → `ssl`. See `DESIGN.md` §4.
- pytest-asyncio loop scope = session (see `DESIGN.md` §14).
- Code, identifiers, comments, commit messages, API error messages: **English**.

## Frontend conventions
- Keep the existing design system (`components/ui.tsx`, Tailwind tokens in `index.css`) and **Ukrainian UI strings**. Do not restyle.
- Domain data comes from the API via TanStack Query; Zustand only for UI state. No tokens or domain data in `localStorage`/`sessionStorage` (UI prefs via `useStored` are fine).
- Types come from the generated OpenAPI schema (`src/api/schema.d.ts`). Do not hand-write API types.
- API money/quantity strings → numbers only at the API boundary helper.
- Dev server stays on port **5180** (`strictPort`).

## Required TODO comments (exact text, see `DESIGN.md` §13)
Leave these greppable markers where specified; do **not** implement the deferred features in v1:
- `# TODO(auth): add email verification (send verification token, set email_verified_at, restrict unverified accounts)`
- `# TODO(auth): extend authentication — TOTP 2FA (pyotp) mandatory for superadmin, password reset flow, invite-only onboarding, credential policy hardening`
- `# TODO(security): add rate limiting and account lockout for login/register (e.g. slowapi or Postgres-backed counters)`
- `# TODO(auth): role management API (assign/revoke roles) intentionally not exposed in v1`

## Boundaries (ask before doing)
- Adding runtime dependencies not listed in `DESIGN.md` §3.
- Changing the auth model, token lifetimes, cookie attributes, or RBAC catalog.
- Anything that stores more personal/financial data than `DESIGN.md` §5 (e.g. full card numbers).
- Deleting data in production-like environments, force-pushing, or editing CI required checks.
- Starting Phase 6 tasks.
