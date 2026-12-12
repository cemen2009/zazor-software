# Frontend derived values → server endpoints (T4.0)

Inventory of every value the old SPA derived from `localStorage` via `calc.ts` / `store.ts`
and where it comes from now. The old logic is kept only as a frozen parity oracle in
`frontend/scripts/legacy/` (not bundled). Money/quantity strings are converted to numbers in
one place: `frontend/src/api/convert.ts`.

## `calc.ts` exports

| Old export | Used by (old) | Now |
|---|---|---|
| `dealQty`, `calcExFee`, `bankFees`, `dealUsdtNet`, `dealUahNet`, `realPrice` | Deals, DealForm, CSV | `qtyUsdt, exFeeUsdt, bankFees, usdtNet, uahNet, realPrice` on every deal (`GET/POST/PATCH /deals`) and on `POST /deals/preview` |
| `countsForTurnover`, `cardUsage`, `cardLimits`, `groupLimits`, `limitGroupOf`, `limitLead`, `limitModeOf`, `bankIdsOf`, `limitKey`, `bankCardsOf`, `bankLimitCard`, `LIMIT_FIELDS` | Cards, DealForm, Dashboard, Planner | `GET /cards`: `limitGroup` + `usage{day,month,tones}` + `tone` per card (server groups by `limit_groups`); DealForm: `usageAfter[]` + `warnings[]` from `/deals/preview`; Planner (any month): `groupUsage[]` from `GET /plans` |
| `limitTone`, `worstTone` | Cards, DealForm, Dashboard | `usage.tones.*` and `tone` on cards; `warnings[].tone` in previews |
| `limitGroups` | Dashboard "attention" banner | cards with server `tone` ∈ {warn, neg}, one per `limitGroupId` |
| `cardFlow`, `dealEntered`, `cardBalance` | Cards, Dashboard, CardForm | `balance` on `GET /cards`; per-card list in `GET /balances` |
| `exchangeBalance`, `capital` | Settings, Dashboard, Layout | `GET /balances` (`exchanges[]`, `onCards`, `frozen`, `exchangeUsdt`, `onExchanges`, `total`) |
| `computeStats`, `statsFor`, `periodRange`, `prevRange`, `PERIODS`, `inRange`, `keyInRange` | Dashboard, Deals | `GET /stats?period=…&compare=true` (`current`, `previous`); periods are resolved on the server in the user's timezone |
| per-day `statsFor` loop (last 30 days) | Dashboard chart + day list | **new** `GET /stats/series?from&to` (§16.2 default) |
| `factByCardDay` | Planner | `fact[]` in `GET /plans?from&to` |
| `dayRange`, `monthRange` | Cards, Planner | server windows (user timezone) |

## `store.ts` selectors / actions

| Old | Now |
|---|---|
| `cards`, `addCard`, `updateCard`, `deleteCard` | `useCards`, `useCardMutations` (`POST/PATCH/DELETE /cards`, `PATCH /limit-groups/{id}`, `PUT /cards/{id}/balance`); delete → `409` offers archive |
| `deals`, `saveDeal`, `deleteDeal` (+ undo toast) | `useDeals` (cursor pages) / `useDealMutations`; delete became **void** with a *restore* undo toast |
| filtered totals on the Deals page | **new** `summary` block on `GET /deals` (§16.1 default) + `period`/`settlement` filters |
| `expenses`, `addExpense`, `deleteExpense` | `/expenses` (`useExpenseMutations`) |
| `setWarm`, `setWarmBank`, `setWarmNote`, `warmNotes` | `GET /warmup`, `PUT /warmup/cells`, `PUT /warmup/notes/{date}` via `src/api/grid.ts` (optimistic, debounced bulk flush) |
| `plans`, `setPlan`, `setPlans` | `GET /plans`, `PUT /plans/cells` via `src/api/grid.ts` |
| `history`, `undo`, `redo` | client-side `useCellHistory` (`src/api/cells.ts`) recording inverse cell operations |
| `settings`, `updateSettings` | `useSettings`, `useUpdateSettings` (`/settings`) |
| `setExchangeBalance` | `PUT /balances/exchanges/{platform}` |
| `replaceAll`, `exportData`, "demo data", "delete all" | `GET /export`, `POST /import/legacy?dryRun&replace`; demo button removed (seeded superadmin), "delete all" removed (§16.3) |
| `expenseBank` | server stores the canonical bank on every expense |

## Kept on the client (display / input helpers only)

- `lib/format.ts` (number/date formatting), `lib/banks.ts` (bank list, colors, labels,
  `canonicalBank` for grouping UI columns, `feeFor` to pre-fill the bank-fee input with the card's
  default — the server stores and re-derives the submitted fees).
- DealForm shows the allocation sum vs. order amount while typing (input feedback); the server
  validates it (`allocation_sum_mismatch`).
- Planner cell states (planned/done/missed) and Warmup counters are presentation of server data.

## Gaps found and API additions (all implemented, documented in DESIGN §9)

1. `GET /stats/series` — dashboard per-day chart.
2. `summary` + `period` + `settlement` on `GET /deals` — Deals totals and filters.
3. `usage.tones` on cards — per-metric bar colours.
4. `groupUsage` on `GET /plans` — planner limits for months other than the current one.
5. `DELETE /expenses/{id}` — the expense list action.
