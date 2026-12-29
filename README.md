<div align="center">

# AlphaNexus

**A full-stack backtesting workbench that tests simple, explainable trading rules against buy-and-hold, and shows every assumption behind the result.**

[![CI](https://github.com/TJA0308/AlphaNexus/actions/workflows/ci.yml/badge.svg)](https://github.com/TJA0308/AlphaNexus/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-95%25-brightgreen)](#testing-and-ci)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?logo=sqlalchemy&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus_metrics-E6522C?logo=prometheus&logoColor=white)

[![Open the live dashboard](https://img.shields.io/badge/▶_Open_the_live_dashboard-2f80ed?style=for-the-badge)](https://alpha-nexus-ashy.vercel.app/)
[![Try the API](https://img.shields.io/badge/Try_the_API-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://alphanexus-api.onrender.com/docs)

<img src="docs/demo.gif" alt="The dashboard shows an AAPL backtest, its trade ledger, then a walk-forward run with a result for each window" width="900">

</div>

> [!NOTE]
> The dashboard runs an example AAPL backtest as soon as it opens. The API runs on Render's free tier, which sleeps when idle. If it has been asleep, the first request can take up to a minute to wake it, and the dashboard tells you while it waits.

**Contents:** [Try it](#try-it-in-60-seconds) · [At a glance](#at-a-glance) · [Architecture](#architecture) · [Engineering decisions](#engineering-decisions) · [Strategies](#strategies) · [API](#api) · [Run it locally](#run-it-locally) · [Testing and CI](#testing-and-ci) · [Limitations](#limitations-and-roadmap)

## Try it in 60 seconds

On the [live dashboard](https://alpha-nexus-ashy.vercel.app/):

1. **Read the first result.** An AAPL backtest loads by itself, with costs, next to buy-and-hold.
2. **Open Trades.** Each row shows when the signal was seen, the bar it filled on, the fill price and the fee.
3. **Open Walk-forward and run it.** Settings are chosen on one period and scored on the next, as a background job.
4. **Change the strategy and press Run Backtest**, then open History to reopen the saved run and verify its replay.

![Walk-forward result: four windows, with a mean train Sharpe of 1.34 falling to 0.14 on unseen data](docs/walk-forward.jpeg)

In this run (captured December 2026) the settings that looked best in training had a mean Sharpe of 1.34 there and 0.14 on the bars that followed. Four short windows are weak evidence either way, and the page says so.

## At a glance

| | |
| --- | --- |
| **What it does** | Runs one of three rule-based strategies on market data, simulates a long-only portfolio with fees and slippage, and compares it with buy-and-hold |
| **Backend** | FastAPI, SQLAlchemy and Alembic (SQLite or PostgreSQL), a database-backed job queue, JSON logs and Prometheus metrics |
| **Frontend** | Next.js and TypeScript, tested with Vitest and Playwright on desktop and phone viewports |
| **Correctness** | Signals trade one bar after they are observed (no look-ahead), and settings that could never trade are refused rather than reported as 0% |
| **Tests** | 242 Python tests (95% line coverage) run on SQLite and PostgreSQL, 67 frontend unit tests, 17 browser scenarios and a 72-scenario benchmark |
| **Performance** | Execution loop over NumPy arrays: 50,000 synthetic bars in about 0.1 s, down from about 2.6 s with `iterrows()` (one Windows laptop) |

## Why I built it

A notebook can compute a backtest return in a few lines, and it can hide exactly the details that decide whether the number means anything: when a signal becomes tradable, how costs are charged, what happens to cash and shares, and whether the comparison with buy-and-hold is fair.

AlphaNexus makes that pipeline inspectable. Data loading, indicators, signals, portfolio simulation, metrics, the API, and the dashboard live in separate layers that are small enough to explain and test one at a time. It is a research and education tool, not a trading system, and it makes no claim that these strategies beat the market. With the default settings, the example on the dashboard shows a strategy losing to buy-and-hold, and the page says so.

## Architecture

```mermaid
flowchart LR
    U([Browser]) --> W["Next.js dashboard<br/>(Vercel)"]
    W --> A["FastAPI<br/>(Render)"]
    A --> E["alphanexus engine<br/>pandas + NumPy"]
    E --> Y[("yfinance<br/>+ 15-minute cache")]
    A -- "history, queued jobs" --> D[("SQLite or<br/>PostgreSQL")]
    K["Job worker<br/>(thread or process)"] -- "claims jobs" --> D
    K --> E
```

<details>
<summary><b>What happens inside one backtest request</b></summary>

<br>

```mermaid
sequenceDiagram
    participant D as Dashboard
    participant A as FastAPI
    participant M as Market data
    participant E as Engine
    participant S as SQLite

    D->>D: Validate the form (dates, windows, thresholds)
    D->>A: POST /backtests
    A->>A: Pydantic validation (422 on bad input)
    A->>M: fetch_prices (cached for 15 min)
    M-->>A: OHLCV (502 if the provider fails)
    A->>E: generate_signals → run_backtest
    E->>E: Indicators → target position → lag one bar → simulate cash and shares
    E-->>A: Equity curve, trades, metrics (400 if the window is too short)
    A->>S: save_run (skipped for ?save=false)
    A-->>D: Typed JSON response
    D->>D: Render metrics, charts, ledger, history
```

</details>

<details>
<summary><b>The engine pipeline, step by step</b></summary>

<br>

```mermaid
flowchart LR
    A[OHLCV data] --> B[Normalize columns]
    B --> C[Calculate indicators]
    C --> D[Target position 0 or 1]
    D --> E[Lag signal one bar]
    E --> F[Simulate cash and shares]
    F --> G[Calculate metrics]
```

The engine is a plain Python package with no dependency on the web layer, so the tests and the benchmark call it directly without starting a server or a browser. More detail is in [docs/architecture.md](docs/architecture.md).

</details>

## Engineering decisions

Click a decision to see the reasoning.

<details>
<summary><b>Signals execute one bar after they are observed</b>: no look-ahead bias</summary>

<br>

An indicator computed from bar `t`'s close cannot also trade at that same close, because you only know the close once the bar is over. Target positions are shifted one bar before trades are generated, so information seen at `t` is acted on at `t+1`. An earlier version got this wrong; fixing it changed the results, and a regression test now holds the behavior in place.

</details>

<details>
<summary><b>Too-short windows are refused, not reported as 0%</b></summary>

<br>

If the date range is shorter than a strategy's warm-up (for example, 50 bars for a 50-bar SMA, plus one for the lag), the indicators never produce a value and the strategy can never trade. The API used to return a confident 0.00% return for that. It now returns a 400 that states how many bars were available and how many are needed. This has to be decided from the window length: an all-zero signal is also exactly what a flat market produces, so the output alone can't tell "no data" from "no trades".

</details>

<details>
<summary><b>The execution loop is sequential, but array-based</b>: over 20× faster at 50k bars</summary>

<br>

Each entry is sized from the cash the previous exit left, so bar `t` depends on every trade before it, and the simulation can't be a single vectorized expression. The cost was never the loop itself; it was `DataFrame.iterrows()`, which builds a pandas Series for every bar. Looping over NumPy arrays gave matching results and took a 50,000-bar run from about 2.6 s to about 0.1 s on one Windows laptop.

</details>

<details>
<summary><b>Sharpe is annualized by the bars the provider actually returns</b></summary>

<br>

yfinance returns seven hourly bars per US trading session. The last one covers only half an hour, but it is still a bar. So the hourly annualization factor is `252 × 7`, not the `252 × 6.5` that the session length suggests. Using `252 × 6.5` instead would understate hourly Sharpe by about 3.6%.

</details>

<details>
<summary><b>Errors are classified by whose fault they are</b>: 400 / 422 / 502</summary>

<br>

A malformed request is a 422 (schema) or a 400 (engine rule, such as the fast SMA not being shorter than the slow one). A provider exception, malformed dataset, or empty download is a 502. An empty download is ambiguous: yfinance can swallow an upstream error, so it does not prove the ticker is invalid. The dashboard turns FastAPI's two error shapes (a string or a list of field errors) into one readable message.

The API accepts one ticker per run. Backtest, replay and walk-forward requests share a limit of 20 per client address per minute per API process; excess requests return 429 with `Retry-After`. Shared history retains the newest 1,000 saved runs. See [deployment settings](docs/deployment.md#public-api-limits) for proxy configuration and scaling limits.

</details>

<details>
<summary><b>Every endpoint has a typed response model</b></summary>

<br>

Pydantic models describe every response, so the [OpenAPI page](https://alphanexus-api.onrender.com/docs) documents the full contract, and `frontend/lib/types.ts` mirrors it. A test fails if an endpoint is added without a response model.

</details>

<details>
<summary><b>The benchmark uses fixed synthetic data, not live downloads</b></summary>

<br>

Network timing and upstream data revisions make live downloads useless for regression timing. The benchmark runs 8 synthetic OHLCV fixtures (trending, mean-reverting, volatile, shock-and-recovery, and so on) × 3 date windows × 3 strategies = 72 scenarios, and CI fails if the p95 engine time goes over 100 ms. See [benchmarks/README.md](benchmarks/README.md).

</details>

<details>
<summary><b>Walk-forward evaluation</b>: tune on one period, score on the next</summary>

<br>

Choosing parameters and measuring them on the same data flatters them. The **Walk-forward** tab cuts the history into rolling windows. In each window, the candidate with the best Sharpe on the train bars is run unchanged on the test bars that follow, and the next window starts one test length later, so test periods never overlap.

```text
|---- train 0 ----|-- test 0 --|
           |---- train 1 ----|-- test 1 --|
                      |---- train 2 ----|-- test 2 --|
```

- A test run starts in cash. Earlier bars only warm up the indicators; no trade happens before the test period.
- Every candidate is scored on the same train bars, after the longest warm-up in the grid. Warm-up days are forced cash; counting them would penalise long windows and understate train Sharpe relative to test Sharpe.
- Degradation is mean train Sharpe minus mean test Sharpe. It is an average of per-window ratios, not the Sharpe of one stitched equity curve.
- One request is limited to 25 candidates, 500 simulation runs and 1,000,000 simulated bars; train windows need at least 60 bars and test windows 20.

**What it does not prove:** that a strategy will make money. Short windows give noisy Sharpe ratios; you still choose the ticker, dates and candidates, and rerunning until the test numbers look good turns them into training data. There is no buy-and-hold comparison per window, and bars after the last full window are not tested. Code: [`alphanexus/walkforward.py`](alphanexus/walkforward.py).

</details>

<details>
<summary><b>Slow work is a background job, queued in the database</b></summary>

<br>

```mermaid
sequenceDiagram
    participant D as Dashboard
    participant A as FastAPI
    participant Q as jobs table
    participant W as Worker

    D->>A: POST /walk-forward/jobs
    A->>Q: insert (queued)
    A-->>D: 202 + job id
    W->>Q: claim (FOR UPDATE SKIP LOCKED)
    W->>W: run walk-forward
    W->>Q: store result or error
    D->>A: GET /jobs/{id} every second
    A-->>D: status, then result
```

A job whose worker disappears is retried up to three times, so it can run more than once; that is safe because it only computes a result. The queue holds at most 50 pending jobs. A message broker would be one more service to run for a queue this small.

</details>

<details>
<summary><b>The engine is long-only by design</b></summary>

<br>

The portfolio holds cash or one long position, so position state, fees, realized PnL, and every trade record can be checked by hand. Short selling or leverage would need margin, borrow costs, and liquidation rules, which makes it a different engine rather than another dropdown option.

</details>

## Strategies

| Strategy | Enter long when | Exit to cash when |
| --- | --- | --- |
| **SMA crossover** | The fast SMA rises above the slow SMA | The fast SMA falls below the slow SMA |
| **RSI mean reversion** | RSI falls below the oversold threshold | RSI rises above the overbought threshold |
| **Bollinger breakout** | The close rises above the upper band | The close falls below the center line |

Every strategy outputs a target position of `1` (long) or `0` (cash); the engine turns changes in that target into trades. Metrics reported: total return, buy-and-hold return, **excess return** (deliberately not called alpha, since there is no beta or risk adjustment), max drawdown, Sharpe ratio, round trips, win rate, and ending equity.

## API

Interactive docs: **[alphanexus-api.onrender.com/docs](https://alphanexus-api.onrender.com/docs)**. You can send real requests from that page.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health |
| `GET` | `/strategies` | Supported strategies |
| `GET` | `/backtests?limit=20` | Recent saved runs, newest first (limit 1–100) |
| `POST` | `/backtests` | Run and save a complete experiment; `?save=false` skips saving |
| `GET` | `/backtests/{id}` | Reopen/export a complete saved experiment |
| `POST` | `/backtests/{id}/replay` | Verify saved inputs reproduce the original result without downloads |
| `POST` | `/walk-forward` | Tune on each train window and score on the following test window; not saved |
| `POST` | `/walk-forward/jobs` | The same work as a background job; returns `202` and a `Location` |
| `GET` | `/jobs/{job_id}` | Job status, and the result once it has succeeded |
| `GET` | `/ready`, `/metrics` | Database check; Prometheus metrics |

New manual runs save their settings, input prices, original results and engine
provenance together. History offers Open and Clone settings; saved results offer
Verify replay and Export experiment JSON. A failed save is explicitly shown.
Legacy runs remain summary-only. See [saved experiments](docs/saved-experiments.md)
for the schema, retention, deployment requirements and full-stack test workflow.

<details>
<summary><b>Example request</b> (copy and paste)</summary>

<br>

```bash
curl -X POST "https://alphanexus-api.onrender.com/backtests?save=false" \
  -H "Content-Type: application/json" \
  -d '{
    "ticker": "AAPL",
    "start": "2024-01-01",
    "end": "2024-12-31",
    "interval": "1d",
    "strategy": "sma_crossover",
    "starting_cash": 10000,
    "fee_bps": 5,
    "slippage_bps": 5,
    "fast_window": 17,
    "slow_window": 50
  }'
```

</details>

<details>
<summary><b>Example response</b> (trimmed: the real one has 252 equity points)</summary>

<br>

```json
{
  "ticker": "AAPL",
  "strategy": "sma_crossover",
  "metrics": {
    "total_return": 0.2793,
    "benchmark_return": 0.4475,
    "excess_return_vs_benchmark": -0.1683,
    "max_drawdown": -0.1175,
    "sharpe_ratio": 1.6673,
    "trade_count": 2,
    "win_rate": 1.0,
    "ending_equity": 12792.6
  },
  "equity_curve": [
    { "date": "2024-01-02T00:00:00", "close": 185.64, "portfolio_value": 10000.0,
      "benchmark_value": 10000.0, "drawdown": 0.0, "signal": 0, "trade_signal": 0 }
  ],
  "trades": [
    { "date": "2024-05-10T00:00:00", "signal_date": "2024-05-09T00:00:00", "close": 183.05,
      "fill_price": 183.14, "fee": 5.0, "trade_signal": 1, "shares": 54.5753,
      "cash": 0.0, "portfolio_value": 9990.01, "realized_pnl": 0.0 }
  ]
}
```

</details>

## Backend operations

- **Database:** SQLite by default. Set `DATABASE_URL` for PostgreSQL. Alembic migrations run on first use, under an advisory lock on PostgreSQL.
- **Background jobs:** the queue is a database table. Workers claim rows with `SELECT ... FOR UPDATE SKIP LOCKED`, a job whose worker disappears is retried up to three times, and the queue holds at most 50 pending jobs. The worker runs inside the API, or separately with `python -m api.worker`.
- **Observability:** every response carries `X-Request-ID`, each request writes one JSON log line, and `/metrics` exposes request counts, latencies and job outcomes. A separate worker process does not export its own job metrics.
- **Docker Compose:** `docker compose up --build` starts the API, a worker and PostgreSQL.

## Run it locally

Requires Python 3.11+ and Node.js 22.

<details open>
<summary><b>macOS / Linux</b></summary>

<br>

```bash
python -m venv .venv && source .venv/bin/activate
make install        # Python dev requirements + frontend packages
make dev-api        # API on http://127.0.0.1:8000
```

In a second terminal:

```bash
echo "NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000" > frontend/.env.local
make dev-web        # dashboard on http://127.0.0.1:3000
```

</details>

<details>
<summary><b>Windows (PowerShell)</b></summary>

<br>

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn api.main:app --reload
```

In a second terminal:

```powershell
cd frontend
Set-Content .env.local "NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000"
npm install
npm run dev
```

</details>

<details>
<summary><b>Docker (API only)</b></summary>

<br>

```bash
docker build -t alphanexus-api .
docker run -p 8000:8000 alphanexus-api
```

</details>

> [!TIP]
> Without `.env.local`, the local dashboard talks to the deployed API. That's handy for UI work, but your local backend changes won't show up.

## Testing and CI

| Check | Command | What it covers |
| --- | --- | --- |
| Lint (Python) | `make lint` | ruff: pyflakes, pycodestyle, import order, bugbear, pyupgrade |
| Tests + coverage | `make coverage` | Domain and API regression tests; fails below 90% coverage |
| Benchmark | `make benchmark` | 72 deterministic scenarios; fails if p95 > 100 ms |
| Frontend | `make frontend-check` | ESLint, `tsc`, Vitest tests, production build |
| Browser (E2E) | `make e2e` | Playwright drives the production build on desktop and phone viewports; API responses come from fixtures generated by the real engine |
| **Everything** | `make check` | All of the above, the same as CI minus the container check |

<details>
<summary><b>What the tests cover</b></summary>

<br>

- **Engine:** signal lag, warm-up refusal, fees and slippage direction, allocation, exactly-zero cash after a full entry, open positions at the end, trade-ledger accuracy
- **Metrics:** drawdown, Sharpe (including annualization and the undefined first return), win rate counted on exits
- **Data:** validated timestamps and OHLCV, caching and cache expiry, ambiguous empty responses and malformed provider data (502)
- **Storage:** round trip, ordering, limit clamping, rollback and upgrading a database made before migrations; CI repeats the suite on PostgreSQL
- **Jobs:** each job is claimed once, abandoned jobs are retried then failed, and crashes do not leak details
- **API:** status codes, the response schema of every endpoint, persistence and `save=false`
- **Frontend:** the API client (both FastAPI error shapes, timeouts), CSV escaping (RFC 4180), form validation, loading messages
- **Browser:** the example run on first visit (sent with `save=false`), every chart actually drawing a series, switching strategy, the trade ledger and history tabs, a 422 shown as a message rather than a crash, the cold-start notice, disabled Run on bad dates, and no sideways scrolling on a phone. The drawdown-chart test fails if the original `<Area>`-in-`<LineChart>` bug is reintroduced.

Market data is stubbed in every test, so the suite never touches the network.

</details>

CI runs on every pull request: Python lint, tests with coverage (the per-file table appears on the run's summary page), the benchmark gate, the frontend checks, the browser tests, and a Docker build that must pass a `/health` check. All four jobs are required before anything can merge into `main`. Dependabot opens weekly dependency updates; patch and minor ones merge automatically once CI passes, and major ones wait for review.

## Project structure

<details>
<summary><b>Show the tree</b></summary>

<br>

```text
alphanexus/             Python engine (no web dependencies)
  data.py                 yfinance loading, normalization, 15-minute cache
  indicators.py           SMA, RSI (Wilder), Bollinger Bands
  strategies.py           Indicator → target position, one-bar lag, warm-up rules
  backtest.py             Cash, shares, fees, slippage, realized PnL
  metrics.py              Return, drawdown, Sharpe, win rate
  walkforward.py          Rolling train/test windows, per-window tuning
  db.py, migrations/      SQLAlchemy tables and Alembic migrations
  storage.py              Run history
  jobs.py                 Database-backed job queue
api/main.py             FastAPI routes, request and response models
frontend/
  app/                    Next.js page, styles, icon
  components/             Controls, metric cards, charts, tables, run history
  lib/                    API client, types, formatting, validation, status (+ Vitest)
benchmarks/             Synthetic fixtures, scenario matrix, timing runner
tests/                  pytest suite
docs/                   Architecture, deployment, saved experiments, demo media
Makefile                One-command dev, test, and CI checks
Dockerfile              API image (checked in CI)
```

</details>

<details>
<summary><b>Dashboard screenshot</b></summary>

<br>

![The dashboard with metrics, equity curve and drawdown for the default AAPL run](docs/dashboard.jpeg)

The default run on first load (AAPL, SMA 17/50, the past year, $10,000, 5 bps fee and slippage), captured December 2026. The dates move each day, so your numbers will differ.

</details>

## Limitations and roadmap

<details>
<summary><b>Known limitations</b> (read before trusting any number)</summary>

<br>

- Long-only, single asset; no leverage, shorting, or options
- Signals fill at the next bar's **close**; no next-open execution or order-book model beyond flat slippage
- Open positions are valued at the final close rather than force-sold
- Prices are split-adjusted but **not dividend-adjusted**, so neither side earns dividends
- Buy-and-hold is shown **without** costs, which makes it a slightly harder benchmark to beat
- Buy-and-hold and Sharpe start on the first bar the strategy can trade; the warm-up bars before it count for neither side
- Bollinger Bands use the sample standard deviation; settings that could never be broken (such as 5 bars with width 2) are rejected
- Walk-forward results are not saved or replayable, and have no per-window buy-and-hold comparison; ordinary backtests are still in-sample
- Annualization and USD formatting assume US equities. Crypto, currency, futures and non-US symbols still run; the dashboard warns when the symbol's shape shows it, but nothing verifies exchange or currency metadata, and the API returns no warning
- Exchange-calendar completeness and exclusion of partial current bars are not yet enforced
- Fees and slippage are limited to 0–1,000 bps per execution, starting cash to $1 trillion and indicator windows to 10,000 bars
- There is no login: history is shared by all visitors
- History is bounded; export important experiments before retention removes them
- yfinance hourly data only reaches back about two years
- Without `DATABASE_URL`, the hosted history is a SQLite file that resets when Render redeploys
- Not load tested

</details>

**Next up:** asset metadata validation, durable hosted storage and ownership, then run comparison and cost sensitivity.

## License

[MIT](LICENSE) © Tejasv Agarwal

> [!WARNING]
> For research and education only. This is not financial advice and does not predict future returns.
