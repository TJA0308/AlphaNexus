# AlphaNexus: review and interview guide

One document for understanding, assessing and defending the project. Checked on
2026-12-29; the accuracy review in section 2 was done at `a4e8f76`, before the two
fixes, PostgreSQL support and the job queue. Confirm what is merged and deployed
before describing it.

AI tools were used to build this project. Present as your own work only what you
directed, checked and can explain. Nothing here is something you "found" until you
have reproduced it yourself.

Contents: [Verdict](#1-verdict) · [Accuracy](#2-accuracy) ·
[Usefulness](#3-relevance-and-usefulness) · [Resume](#4-resume-and-interview-strength) ·
[Workflow](#5-how-it-works) · [Walk-forward](#6-walk-forward-evaluation) ·
[Questions](#7-interview-questions) · [Study order](#8-study-order)

## 1. Verdict

A solid student project for backend and full-stack internships: a complete path
from form to stored, replayable result, with unusually explicit assumptions and
good tests. The arithmetic checked below is correct. The weak part is what the
numbers can tell anyone: three textbook strategies, one asset, price returns
only, and no estimate of statistical uncertainty. It is a learning tool, not
evidence that any strategy works, and there are no known users.

## 2. Accuracy

### Checked by hand against the code

| Area | Check | Result |
| --- | --- | --- |
| Signal lag | SMA 2/3 on the ten-line example in section 5 | First signal at bar 3, fill at bar 4's close. Matches |
| Buy | $1,000, close 14, 100 bps fee and slippage | Fill 14.14, fee 9.901, 70.0211 shares, cash exactly 0. Matches |
| Sell | Same shares at close 9 | Fill 8.91, fee 6.239, cash 617.65, PnL -382.35. Matches |
| 50% allocation | Same series | Cash 500 after entry, 808.82 at end. Matches |
| Return, drawdown | Same series | -38.235% and -38.235% (benchmark -25%, from bar 3, the first bar SMA 2/3 can trade). Matches |
| Sharpe | mean / sample std x √252 by hand | -10.549 both ways |
| RSI | closes 10, 11, 10, 12, 11, 13, window 3 | 75, 54.545, 75 (Wilder smoothing). Matches |
| Bollinger | closes 1 to 5, window 5, width 2 | Upper 6.162. Uses the **sample** standard deviation; the population version would give 5.828 |
| Walk-forward split | 16 bars, train 10, test 3 | [0,10)→[10,13), [3,13)→[13,16). Matches |
| Walk-forward scoring | Example in section 6 | Choice, both Sharpes and test return match hand values |
| Test leakage | Reading `optimize` and `walk_forward` | The choice receives only the train slice. No leakage found |

### Defects and misleading behavior

No calculation in the table was wrong. These are the problems found, worst first.
Two more were found and have since been fixed, each with a regression test:
buy-and-hold was invested during the indicator warm-up while the strategy could
not be (+65.1% against +49.4% on a steady rise), and narrow Bollinger windows
with a wide band silently never traded. Those below are still open.

| Severity | Problem | Reproduction |
| --- | --- | --- |
| Medium (interpretation) | Walk-forward "degradation" is expected to be positive even when there is nothing to find, because the train score is the best of several. The screen gives no noise estimate | 100 random walks, 504 bars, 6 SMA pairs, 120/30, default costs: mean train Sharpe 0.69, mean test -0.34, degradation positive in 97 of 100 |
| Low | A position open at the end is valued at the close with no exit cost. This also applies to every walk-forward test window | $1,000, closes 10 to 14, SMA 2/3, 100 bps each: reported 1,055.70; selling would leave 1,034.69 |
| Low | A candidate that never trades scores 0 and beats every losing candidate | Closes `[10,11,12,11,10,9,8,7,6,5]`, RSI window 2: oversold 0.001 (no trades) is chosen over oversold 60 (Sharpe -22) |
| Low | Because all candidates are scored after the longest warm-up, adding one long-window candidate can change the winner among the others. This keeps the comparison fair within a run, but results depend on the whole grid | Random walk, `default_rng(seed=4)`, 200 bars: grid {5/20, 10/30} picks 10/30; adding 30/100 picks 5/20 |
| Low | One walk-forward request counts once against the rate limit but can run about 500 backtests (6.5 s for 468 runs on the review laptop) | `check_walk_forward_work` limits one request, not total CPU per minute beyond the request count |
| Very low | Identical non-zero returns give an astronomically large Sharpe, because the computed standard deviation is not exactly 0 | `sharpe_ratio(pd.Series([0.01]*30))` returns about 9e16. Unlikely with real prices |
| Very low | Walk-forward UI: its badges omit interval, cash and allocation; an invalid sidebar SMA value blocks it although it uses its own candidate lists; the "longest window at most half the train window" rule is only reported after the request | Set train 60 with a slow candidate of 50 |

Data caveats: one missing or inconsistent row from the provider rejects the whole
request (a deliberate choice not to repair data); a run ending today can include
an unfinished bar; symbols outside US equities still run, and the warning is a
guess from the symbol's shape (`^N225` gets none).

The later changes reviewed: keeping the 90 s timeout armed while the body is read
is correct; scoring after the longest warm-up is correct and fairer than counting
forced-cash bars; the walk-forward tab keeps its state when you switch tabs; the
asset warning is a heuristic, as it says.

### Claims that were corrected

- "About 8.8 s to 0.17 s (50x)" for 50,000 bars did not reproduce. Measured
  here: 2.61 s before the change, 0.085 s right after it, 0.117 s on the current
  engine (which records more per trade): about 22x to 31x. Results of old and new
  engine at that commit matched.
- A worked trade in the older codebase review ended at $1,056.44; it is $1,056.87.

## 3. Relevance and usefulness

**Who could realistically use it:** someone learning how a backtest works, a
student comparing how costs change a simple rule, or you, demonstrating
engineering. A trader or researcher would not rely on it, and no one has been
shown to use it.

**What it does well:** states the execution rule, costs and limits; shows fills,
fees and cash per trade; saves inputs so a result can be replayed.

**What a reviewer would expect and will not see:**

- Dividends (price return only, on both sides)
- Costs on buy-and-hold, and warm-up data from before the start date (both sides
  wait through the warm-up instead, so part of the chosen range is unused)
- Benchmark Sharpe and drawdown: only its total return is reported, so risk
  cannot be compared
- CAGR, volatility, exposure time (share of bars invested), Sortino, risk-free rate
- Any confidence interval or significance test
- Next-open fills, market impact, partial fills
- Several assets, portfolios, shorting
- Exchange calendars or instrument metadata
- Accounts or durable storage: history is shared, public, and lost on redeploy

Compared with established libraries (backtesting.py, vectorbt, Backtrader,
Zipline) it does far less research. Do not compete on that. The case for it is
that you can explain every line of the path from input to number.

## 4. Resume and interview strength

| Role | Strength | Why, and what is missing |
| --- | --- | --- |
| Backend / full-stack SWE | Good | REST API design, PostgreSQL with migrations, job queue, observability, Docker Compose, CI. Missing auth and load evidence |
| Fintech engineering | Good | Auditable ledger, explicit cost model, awareness of look-ahead. Missing data policies and calendars |
| Test / developer tooling | Good | Several test layers, deterministic fixtures, replay |
| Data engineering | Partial | Snapshots with hashes and provenance. No pipeline or scale |
| Quant developer | Limited to fair | Correct basic conventions. Depth and performance demands are higher |
| Quant research / ML | Weak | No statistics beyond Sharpe, no model |

### Resume bullets (verified on this branch)

Use three, only after the work is merged, and only if you can explain every term.
Nothing here has been load tested or run in production on PostgreSQL.

- Built a backtesting web app (Python, FastAPI, SQLAlchemy, PostgreSQL/SQLite,
  Next.js/TypeScript) with REST APIs, Alembic migrations, replayable saved runs
  and walk-forward evaluation.
- Added an asynchronous job queue on PostgreSQL (`FOR UPDATE SKIP LOCKED`, retries,
  backpressure), structured JSON logging with request IDs, and Prometheus metrics.
- Tested with 242 Python tests (95% line coverage) run on SQLite and PostgreSQL,
  67 frontend unit tests and Playwright browser tests, with GitHub Actions CI and
  Docker Compose.
- Cut simulation time on 50,000 synthetic bars from about 2.6 s to about 0.1 s
  by replacing pandas `iterrows()` with a NumPy-array loop (local measurement).

Re-run the counts before quoting them (commands in the [README](../README.md#testing-and-ci)).

## 5. How it works

```text
ControlsPanel / page.tsx        screen, form state
  validateRequest()             quick checks in the browser
  runBacktest() (lib/api.ts)    POST /backtests, 90 s timeout
create_backtest() (api/main.py) Pydantic, rate limit, config checks
  fetch_prices() (data.py)      cache or yfinance, normalize, validate_prices()
  run_backtest() (backtest.py)
    generate_signals()          indicators -> target position -> lag one bar
    cash/shares loop
    summarize_performance()     metrics.py
  backtest_response()           typed response
  make_snapshot(), save_run()   experiments.py, storage.py (SQLite or PostgreSQL)
page.tsx                        metrics, charts, ledger, exports
```

### Step by step, with reasons

1. **Screen.** `frontend/app/page.tsx` holds the form and the last result, stored
   *with the request that made it* so editing the form cannot relabel old output.
   Dates are filled after mount because the page is prerendered at build time.
   The first automatic run uses `save=false` so shared history is not filled.
2. **Request.** `lib/api.ts` `request()` turns FastAPI's two error shapes (text,
   or a list of field errors) into one message. The 90 s limit allows for the
   free server waking from sleep.
3. **API.** `create_backtest` applies `enforce_backtest_limit` (20 per minute per
   client, in memory), then `configs()` checks strategy and portfolio settings
   **before** downloading anything. Status codes follow whose fault it is: 422
   wrong shape, 400 rule broken, 429 too many, 502 data provider, and for saved
   runs 404, 409, 503.
4. **Data.** `fetch_prices` caches 32 windows for 15 minutes behind a lock and
   returns copies. `validate_prices` rejects duplicate dates, non-positive or
   non-finite prices and inconsistent OHLC rather than silently dropping rows.
   An empty download is a 502 because yfinance can hide an outage that way.
5. **Signals.** `generate_signals` sets a target of 1 (hold) or 0 (cash), then
   `shift(1)`: a close is only known once the bar ends, so it is acted on at the
   next bar's close. `trade_signal` is the change in target.
   - SMA: long while the fast average is above the slow one.
   - RSI: enter below `oversold`, leave above `overbought`, otherwise keep the
     previous state (`ffill`).
   - Bollinger: enter above the upper band, leave below the middle line.
   `warmup_bars` makes too-short date ranges an error instead of a false 0%.
6. **Simulation.** `run_backtest` loops bar by bar because each trade's size
   depends on the cash the last one left. Buy: `spent = cash x allocation`,
   `shares = spent / (1+fee) / (close x (1+slippage))`. Sell:
   `cash += shares x close x (1-slippage) x (1-fee)`. Every bar,
   `value = cash + shares x close`. NumPy arrays replaced `iterrows()`, which
   built a pandas object per row.
7. **Metrics.** Total return = end/start - 1. Excess return is a plain difference,
   not called alpha because there is no beta adjustment. Drawdown = value /
   highest value so far - 1. Sharpe = mean bar return / sample std x √(bars per
   year): 252 daily, 252x7 hourly (seven bars per US session, the last one short),
   risk-free rate 0. Round trips and win rate count completed exits only.
8. **Storage.** `make_snapshot` keeps the request, the input rows and their
   SHA-256, results and library versions. `save_run` writes summary and snapshot
   in one transaction and trims old runs. If saving fails the result is still
   returned with `save_warning`: history is secondary to the answer.
9. **Replay.** `replay_experiment` reruns the saved rows with the *installed*
   engine and `results_match` compares with tolerances. It detects a change; it
   does not restore the old engine. The hash detects corruption, not tampering.
10. **Response.** Pydantic response models define the contract, mirrored by hand
    in `frontend/lib/types.ts`.

### A backtest you can do on paper

$1,000, 100 bps fee, 100 bps slippage, SMA 2/3.

| Bar | Close | Fast | Slow | Target after lag | Action | Value |
| ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 0 | 10 | | | 0 | | 1000.00 |
| 1 | 10 | 10.0 | | 0 | | 1000.00 |
| 2 | 10 | 10.0 | 10.00 | 0 | | 1000.00 |
| 3 | 12 | 11.0 | 10.67 | 0 | fast > slow is first seen here | 1000.00 |
| 4 | 14 | 13.0 | 12.00 | 1 | buy 70.0211 at 14.14, fee 9.90 | 980.30 |
| 5 | 11 | 12.5 | 12.33 | 1 | | 770.23 |
| 6 | 9 | 10.0 | 11.33 | 1 | fast < slow seen here | 630.19 |
| 7 | 9 | 9.0 | 9.67 | 0 | sell at 8.91, fee 6.24 | 617.65 |

Say what it shows: the one-bar delay means buying at 14, not 12. That is the
price of not using information you did not have.

## 6. Walk-forward evaluation

**Problem:** pick the best settings on some data and measure them on the same
data, and the number flatters them. **Method:** choose on a train window, then
measure that unchanged choice on the bars after it; move forward by one test
length and repeat.

Code: `buildGrid` (`lib/walkforward.ts`) → `POST /walk-forward/jobs` → worker →
`create_walk_forward` (checks size with `check_walk_forward_work`) →
`walk_forward` → `split_windows`, `optimize`, `run_backtest`. Nothing is saved.

**Worked example.** $1,000, no costs, closes
`10 9 10 11 12 11 12 13 14 15 | 16 15 14`, candidates SMA 2/3 and 2/5, train 10,
test 3. (The engine allows these tiny sizes; the API requires at least 60 and 20.)

1. The longest warm-up is 2/5, so both candidates are scored from bar 5.
2. Train Sharpe: 2/3 = 17.18, 2/5 = 27.84. Choose 2/5. It bought at 11 and its
   value went 1000, 1090.91, 1181.82, 1272.73, 1363.64.
3. The test run starts again with $1,000 in cash. Train bars only warm up the
   averages (`trade_start`). The target is already "long", so it buys the first
   test bar at 16: values 1000, 937.50, 875.
4. Test return -12.5%, test Sharpe -18.30. Degradation = 27.84 - (-18.30) = 46.14.

Those huge numbers are the lesson: Sharpe from a few bars is mostly noise.
Roughly, the standard error of an annualized daily Sharpe is √(252 / bars): about
2.9 for a 30-bar test window and 1.45 for 120 bars (assumes independent
returns). A gap of 1 between train and test on a few windows means very little.

What it does **not** do: prevent overfitting (you still choose ticker, dates and
candidates), compare with buy-and-hold, chain test windows into one equity curve
(it averages per-window Sharpes), or test trailing bars.

## 7. Interview questions

**What did you build, in a minute?** A web app that runs a simple trading rule on
historical prices with costs and compares it with buying and holding. The focus
is that each number can be traced: when the signal was seen, when it filled, what
it cost.

**Did you use AI?** Answer truthfully and specifically, for example: "Yes,
heavily, for implementation and review. Here is what I decided, what I checked by
hand, and a limitation I can show you." Only say it if each part is true.

**Why the one-bar delay?** See the paper example. Filling at the next close is
still an idealisation; next open with spread would be more realistic.

**Is there any look-ahead left?** Signals use only past closes, and walk-forward
choices use only train bars. But choosing tickers and settings after seeing
history is bias the code cannot remove.

**Why is the loop not vectorized?** Position size depends on earlier trades. It is
O(n). The speedup came from avoiding per-row pandas objects, not a new algorithm.

**Why does your strategy lose to buy-and-hold?** Time out of the market,
plus costs. In a rising market that is expected. Warm-up is not the reason: both
sides start on the first bar the strategy can trade.

**What does a Sharpe of 1.5 mean here?** Little by itself: one asset, one period,
no risk-free rate, standard error near 1 for a year of daily data, and possibly
chosen after trying several settings.

**Why mean/std with √252?** Scales per-bar mean (grows with T) over standard
deviation (grows with √T). It assumes independent returns.

**How is Wilder RSI different from a plain EWM?** It seeds the average with the
mean of the first window of changes, then applies `(previous x (n-1) + new) / n`.

**Why SQLite and PostgreSQL?** SQLite needs no server, so a fresh checkout just
runs. PostgreSQL is for when history must survive redeploys or several processes
share it. SQLAlchemy lets one set of queries serve both; CI runs the tests on
each. The live free deployment uses SQLite unless `DATABASE_URL` is set.

**Why migrations?** To change the schema of a database that already has rows.
Alembic records the applied version. The first migration skips existing tables,
so databases from before it upgrade in place.

**Why a job queue?** A walk-forward can take seconds. The API answers `202` at
once and the client polls, so no request is held open while it computes.

**How do two workers avoid running the same job?** On PostgreSQL the claim uses
`FOR UPDATE SKIP LOCKED`: a second worker passes over the locked row. The update
also requires `status = 'queued'`, which is what protects SQLite.

**What if a worker dies mid-job?** After 5 minutes the job is queued again, up to
3 attempts. So delivery is at least once. That is safe here because a job only
computes; a job that sent money or email would need an idempotency key.

**Why not Redis or Celery?** One more service to run, for a queue capped at 50
jobs. I would change that if polling the database showed up as load.

**Why poll, not WebSockets?** Simpler, works through any proxy, and one request a
second is cheap for jobs that last seconds.

**How would you debug a slow request in production?** Find its `X-Request-ID` in
the JSON logs; check the latency histogram at `/metrics` to see if it is one
route or all of them. There is no tracing or alerting.

**What is missing for real production?** Authentication, a shared rate limiter,
protected `/metrics`, per-user job ownership, and load testing.

**Does CORS secure the API?** No. It only restricts browsers. The API is public
and unauthenticated; anyone can read saved runs.

**What if it ran on several servers?** Cache and rate limit are per process, so
limits multiply and caches diverge; they would move to a shared store or gateway.

**What do the tests not prove?** Coverage shows lines ran, not that conventions
are right. Browser tests use recorded responses; the single integration test uses
synthetic prices; nothing tests the live provider.

**What does the benchmark show?** Engine time on 8 synthetic series x 3 periods x
3 strategies. No network, rendering or load.

**Worst weakness?** Pick one from section 2, reproduce it live, and say how you
would fix it. A good second story is a fixed one: buy-and-hold used to be invested
during the warm-up. Both sides now start together; loading earlier bars would be
better still, because no part of the chosen range would be wasted.

**What next?** Fuller benchmark comparison (pre-loaded warm-up bars, costs, Sharpe
and drawdown), next-open fills, dividends, then uncertainty estimates. More
indicators would add little.

## 8. Study order

1. Do the paper backtest, then change one cost and predict the result.
2. Read `strategies.py`, `backtest.py`, `metrics.py`, `indicators.py` (all short).
3. Redo the walk-forward example, then read `walkforward.py`.
4. Trace one request with the browser's network tab: `page.tsx` → `lib/api.ts` →
   `api/main.py` → `data.py`.
5. Save, reopen and replay a run; read `experiments.py`, `storage.py` and `db.py`.
   Then start `docker compose up` and follow one job through `jobs.py` and `worker.py`.
6. Run the tests and benchmark; open one test per area and explain what would
   make it fail.
7. Reproduce two defects from section 2. Try fixing one yourself, test first.
8. Practise the one-minute and five-minute explanations out loud.
