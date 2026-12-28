# Build status

Updated 2026-12-29 for branch `feat/walk-forward-ui` (not pushed or deployed).

## Completed

- Validated inputs and auditable fills, fees and cash balances.
- Saved experiments with reopen, clone, replay and JSON export.
- Walk-forward evaluation in the engine, API and dashboard.
- US-equity/USD assumption and symbol-shape warning next to results.

## Verification on this date

Local, in a fresh virtual environment (Python 3.13.6, pandas 3.1.2):

- 229 Python tests passed, 98% line coverage; Ruff passed.
- 72/72 benchmark scenarios; median 21 ms, p95 26 ms.
- 65 frontend unit tests, ESLint, type check and production build passed.
- 34 browser tests (17 scenarios on desktop and mobile, installed Edge) and
  one real browser/API/SQLite integration test passed.
- Docker and hosted CI were not run.

## Next

1. Fix the defects listed in the [review and interview guide](interview-guide.md).
2. Validate instrument metadata and define session/partial-bar policies.
3. Make storage durable and add ownership.
4. Add experiment comparison and cost sensitivity.
