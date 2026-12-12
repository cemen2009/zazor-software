# ZAZOR frontend

React 19 + Vite 8 + Tailwind 4. Domain data comes from the API (`/api/v1`) through TanStack Query;
Zustand keeps UI state only (toasts, deal form, undo history). Ukrainian UI copy.

```
npm ci
npm run dev          # http://localhost:5180, proxies /api → http://localhost:8000
npx tsc -p .         # type check (TypeScript 7)
npx vitest run       # unit tests (API client, cell sync/undo)
npm run build
```

## API types

`src/api/schema.d.ts` is generated from the backend OpenAPI schema — never edit it by hand:
```
npm run api:tools    # once: installs openapi-typescript (+ TypeScript 5) in tools/openapi
npm run api:types    # from ../backend/openapi.json (make openapi regenerates both)
```

## Layout

- `src/api/client.ts` — fetch wrapper: in-memory access token, single-flight refresh on 401,
  problem+json → `ApiError`, GET retries + "server is waking up" banner.
- `src/api/convert.ts` — the only place where API decimal strings become numbers.
- `src/api/hooks.ts` — Query hooks/mutations per resource; `src/api/grid.ts` + `cells.ts` —
  optimistic planner/warmup cells with debounced bulk saves and client-side undo/redo.
- `src/api/auth.tsx` — auth context, `useCan(permission)`, admin detection.
- `scripts/export-golden.ts` — parity fixtures from the frozen old logic in `scripts/legacy/`
  (`TZ=Europe/Kyiv npx tsx scripts/export-golden.ts`).

Bundle (production build): ~448 kB JS (133 kB gzip) + self-hosted Inter (latin, latin-ext, cyrillic).
