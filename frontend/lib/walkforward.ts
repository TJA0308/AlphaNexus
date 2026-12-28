import type { BacktestRequest, Strategy, StrategyParams } from "./types";

// Mirrors MAX_GRID_SIZE in api/main.py.
export const MAX_GRID_SIZE = 25;

// The candidate values, typed as comma-separated lists.
export type GridLists = { fast: string; slow: string; rsi: string; band: string; width: string };

export const DEFAULT_GRID_LISTS: GridLists = {
  fast: "5, 10, 20",
  slow: "30, 50",
  rsi: "7, 14, 21",
  band: "10, 20, 30",
  width: "1.5, 2",
};

function parseList(text: string, isValid: (value: number) => boolean): number[] | null {
  const parts = text.split(",").map((part) => part.trim()).filter(Boolean);
  const values = [...new Set(parts.map(Number))];
  return values.length && values.every(isValid) ? values : null;
}

const isWindow = (value: number) => Number.isInteger(value) && value >= 2 && value <= 10_000;
const isWidth = (value: number) => value > 0 && value <= 100;

function combine(
  strategy: Strategy,
  lists: GridLists,
  form: BacktestRequest,
): Partial<StrategyParams>[] | null {
  if (strategy === "sma_crossover") {
    const fast = parseList(lists.fast, isWindow);
    const slow = parseList(lists.slow, isWindow);
    if (!fast || !slow) return null;
    return fast.flatMap((fast_window) =>
      slow.filter((slow_window) => fast_window < slow_window).map((slow_window) => ({ fast_window, slow_window })),
    );
  }
  if (strategy === "rsi_mean_reversion") {
    const windows = parseList(lists.rsi, isWindow);
    return windows?.map((rsi_window) => ({ rsi_window, oversold: form.oversold, overbought: form.overbought })) ?? null;
  }
  const windows = parseList(lists.band, isWindow);
  const widths = parseList(lists.width, isWidth);
  if (!windows || !widths) return null;
  return windows.flatMap((band_window) => widths.map((band_std) => ({ band_window, band_std })));
}

// Every combination of the listed values, or a message saying why there is none.
export function buildGrid(
  form: BacktestRequest,
  lists: GridLists,
): { grid: Partial<StrategyParams>[]; error: null } | { grid: null; error: string } {
  const grid = combine(form.strategy, lists, form);
  if (!grid) return { grid: null, error: "Candidate lists need comma-separated positive numbers (windows: whole, 2 or more)." };
  if (!grid.length) return { grid: null, error: "Every fast window must have a longer slow window to pair with." };
  if (grid.length > MAX_GRID_SIZE) {
    return { grid: null, error: `${grid.length} candidates is too many; the limit is ${MAX_GRID_SIZE}.` };
  }
  return { grid, error: null };
}

export function describeParams(strategy: Strategy, params: StrategyParams) {
  if (strategy === "sma_crossover") return `SMA ${params.fast_window} / ${params.slow_window}`;
  if (strategy === "rsi_mean_reversion") return `RSI ${params.rsi_window} (${params.oversold} / ${params.overbought})`;
  return `Bands ${params.band_window}, ${params.band_std}σ`;
}
