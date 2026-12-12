# Parity tests (T2.10)

`golden.json` is produced by the **old** client-side logic (`frontend/src/lib/calc.ts`) and is the
oracle for `test_parity.py`, which imports each dataset through `POST /api/v1/import/legacy` and
compares the server's results at 6 dp.

Datasets: `demo` (`buildDemo()`), `edge-out`, `edge-in`, `edge-both` (hand-made, deterministic:
shared bank group with an archived card, FOP account, split allocations, transit and custom fees,
deals entered before/after card and exchange checkpoints, expenses before/on/after the checkpoint
day, a deal at 23:30 local time).

Compared: period stats (all-time, every day with activity, a 7-day window), card balances,
exchange balances, limit-group usage (day/month at the dataset's `at`), planner fact,
`realPrice` of every deal, and capital (capital is compared on the API's 2-dp output, ±0.005).

## Regenerate

```
cd frontend
TZ=Europe/Kyiv npx tsx scripts/export-golden.ts          # bash
$env:TZ='Europe/Kyiv'; npx tsx scripts/export-golden.ts   # PowerShell
```
(`npm run golden` does the same on bash-like shells.) The script also rewrites
`backend/app/seed/demo.json` (the superadmin demo seed, card numbers stripped). Commit both files.

The timezone must be Europe/Kyiv: `calc.ts` uses the machine's local day boundaries, the backend
uses the user's timezone (default `Europe/Kyiv`).

## Deliberate differences (DESIGN §8.9) and how the datasets avoid them

- No voided deals and no post-checkpoint edits (old app could not void; edits changed history).
- Expenses: old rule "expense date ≥ checkpoint day", new rule `posted_at > checkpoint.as_of`.
  The legacy import posts an expense at the end of its local day (capped at import time), which
  reproduces the old rule for imported data; the datasets cover before/same/after-day expenses.
- Money is compared with a 6-dp absolute tolerance because the oracle uses binary floats.
- No other mismatches are known.
