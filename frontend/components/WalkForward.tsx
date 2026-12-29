"use client";

import { useState } from "react";

import { runWalkForward } from "../lib/api";
import { barLabel, percent } from "../lib/format";
import { STRATEGY_LABELS, type BacktestRequest, type WalkForwardRequest, type WalkForwardResponse } from "../lib/types";
import { validateRequest } from "../lib/validation";
import { DEFAULT_GRID_LISTS, buildGrid, describeParams, type GridLists } from "../lib/walkforward";
import { AssetNote } from "./AssetNote";
import { DataTable } from "./DataTable";

const LIST_FIELDS: Record<BacktestRequest["strategy"], [keyof GridLists, string][]> = {
  sma_crossover: [["fast", "Fast SMA candidates"], ["slow", "Slow SMA candidates"]],
  rsi_mean_reversion: [["rsi", "RSI window candidates"]],
  bollinger_breakout: [["band", "Band window candidates"], ["width", "Band width candidates (σ)"]],
};

type Completed = { request: WalkForwardRequest; response: WalkForwardResponse };

// Market, dates, strategy and costs come from the sidebar; the candidates and
// window sizes are set here.
export function WalkForward({ form }: { form: BacktestRequest }) {
  const [lists, setLists] = useState<GridLists>(DEFAULT_GRID_LISTS);
  const [trainBars, setTrainBars] = useState(120);
  const [testBars, setTestBars] = useState(30);
  const [completed, setCompleted] = useState<Completed | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const candidates = buildGrid(form, lists);
  const sizesValid = Number.isInteger(trainBars) && trainBars >= 60 && trainBars <= 5000
    && Number.isInteger(testBars) && testBars >= 20 && testBars <= 5000;
  const problem = validateRequest(form) ?? candidates.error
    ?? (sizesValid ? null : "Train needs 60 to 5,000 bars and test 20 to 5,000.");

  async function run() {
    if (problem || !candidates.grid) return;
    const request: WalkForwardRequest = {
      ticker: form.ticker.trim(),
      start: form.start,
      end: form.end,
      interval: form.interval,
      strategy: form.strategy,
      starting_cash: form.starting_cash,
      fee_bps: form.fee_bps,
      slippage_bps: form.slippage_bps,
      allocation: form.allocation,
      train_bars: trainBars,
      test_bars: testBars,
      grid: candidates.grid,
    };
    setLoading(true);
    setError("");
    setCompleted(null);
    try {
      setCompleted({ request, response: await runWalkForward(request) });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Walk-forward failed.");
    } finally {
      setLoading(false);
    }
  }

  const rows = completed?.response.windows.map((window, index) => {
    const day = (date: string) => barLabel(date, completed.request.interval);
    return {
      window: index + 1,
      train: `${day(window.train_start)} – ${day(window.train_end)}`,
      test: `${day(window.test_start)} – ${day(window.test_end)}`,
      chosen: describeParams(completed.response.strategy, window.params),
      train_sharpe: window.train_sharpe.toFixed(2),
      test_sharpe: window.test_sharpe.toFixed(2),
      test_return: percent(window.test_return),
      executions: window.executions,
    };
  }) ?? [];

  return (
    <section className="panel">
      <div className="panel-header">
        <h3>Walk-forward evaluation</h3>
        <span className="muted">Tune on one period, score on the next</span>
      </div>
      <p className="muted">
        A single backtest can flatter settings you picked while looking at the same data. Here the history is cut
        into windows: the candidate with the best Sharpe on each train period is then scored on the test period that
        follows. Ticker, dates, strategy, costs and RSI thresholds come from the settings panel; its other strategy
        values are not used.
      </p>

      <div className="walk-fields">
        {LIST_FIELDS[form.strategy].map(([key, label]) => (
          <div className="field" key={key}>
            <label htmlFor={`wf-${key}`}>{label}</label>
            <input id={`wf-${key}`} value={lists[key]} onChange={(event) => setLists({ ...lists, [key]: event.target.value })} />
          </div>
        ))}
        <div className="field">
          <label htmlFor="wf-train">Train bars</label>
          <input id="wf-train" type="number" min={60} max={5000} value={Number.isNaN(trainBars) ? "" : trainBars}
            onChange={(event) => setTrainBars(event.target.valueAsNumber)} />
        </div>
        <div className="field">
          <label htmlFor="wf-test">Test bars</label>
          <input id="wf-test" type="number" min={20} max={5000} value={Number.isNaN(testBars) ? "" : testBars}
            onChange={(event) => setTestBars(event.target.valueAsNumber)} />
        </div>
      </div>

      <div className="export-actions">
        <button className="primary-button" disabled={loading || Boolean(problem)} onClick={() => void run()}>
          {loading ? "Running..." : "Run walk-forward"}
        </button>
      </div>
      {problem ? <p className="warning">{problem}</p> : null}
      {error ? <p className="error" role="alert">{error}</p> : null}

      {completed ? (
        <>
          <div className="badge-row walk-badges">
            {[
              completed.response.ticker,
              STRATEGY_LABELS[completed.response.strategy],
              `${completed.request.start} → ${completed.request.end}`,
              `${completed.request.grid.length} candidates`,
              `${completed.request.train_bars} train / ${completed.request.test_bars} test bars`,
              `${completed.request.fee_bps} + ${completed.request.slippage_bps} bps costs`,
            ].map((badge) => <span className="badge" key={badge}>{badge}</span>)}
          </div>
          <AssetNote ticker={completed.response.ticker} />
          <div className="metrics">
            {[
              ["Mean train Sharpe", completed.response.mean_train_sharpe],
              ["Mean test Sharpe", completed.response.mean_test_sharpe],
              ["Degradation (train − test)", completed.response.sharpe_degradation],
            ].map(([label, value]) => (
              <div className="metric" key={label}>
                <span>{label}</span>
                <strong>{Number(value).toFixed(2)}</strong>
              </div>
            ))}
          </div>
          <DataTable rows={rows} emptyMessage="No windows." />
          <p className="muted">
            {completed.response.windows.length} test window(s) from {completed.response.bars} bars;
            {" "}{completed.response.unused_bars} trailing bar(s) did not fill another window and were not tested.
            Results are not saved to history.
          </p>
        </>
      ) : null}

      <h4>Reading the result</h4>
      <ul className="muted">
        <li>Positive degradation means the chosen settings did worse on data the choice never saw.</li>
        <li>Low degradation does not make a strategy good: train and test can both be poor. A Sharpe of 0 can simply
          mean no trades.</li>
        <li>Short windows give very noisy Sharpe ratios, and a handful of windows is weak evidence.</li>
        <li>You still choose the ticker, dates and candidates. Rerunning until the test numbers look good turns them
          into training data.</li>
        <li>There is no buy-and-hold comparison here, and nothing predicts future returns.</li>
      </ul>
    </section>
  );
}
