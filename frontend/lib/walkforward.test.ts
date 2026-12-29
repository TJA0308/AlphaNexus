import { describe, expect, it } from "vitest";

import type { BacktestRequest, StrategyParams } from "./types";
import { DEFAULT_GRID_LISTS, buildGrid, describeParams } from "./walkforward";

const form = { strategy: "sma_crossover", oversold: 25, overbought: 75 } as BacktestRequest;

describe("buildGrid", () => {
  it("pairs each fast window with every longer slow window", () => {
    const { grid } = buildGrid(form, { ...DEFAULT_GRID_LISTS, fast: "5, 40", slow: "30,50" });
    expect(grid).toEqual([
      { fast_window: 5, slow_window: 30 },
      { fast_window: 5, slow_window: 50 },
      { fast_window: 40, slow_window: 50 },
    ]);
  });

  it("uses the sidebar's RSI thresholds and ignores repeated values", () => {
    const { grid } = buildGrid({ ...form, strategy: "rsi_mean_reversion" }, { ...DEFAULT_GRID_LISTS, rsi: "7, 7" });
    expect(grid).toEqual([{ rsi_window: 7, oversold: 25, overbought: 75 }]);
  });

  it("crosses band windows with widths", () => {
    const { grid } = buildGrid({ ...form, strategy: "bollinger_breakout" }, DEFAULT_GRID_LISTS);
    expect(grid).toHaveLength(6);
  });

  it("explains unusable lists", () => {
    expect(buildGrid(form, { ...DEFAULT_GRID_LISTS, fast: "5, x" }).error).toMatch(/comma-separated/);
    expect(buildGrid(form, { ...DEFAULT_GRID_LISTS, fast: "" }).error).toMatch(/comma-separated/);
    expect(buildGrid(form, { ...DEFAULT_GRID_LISTS, fast: "60" }).error).toMatch(/longer slow window/);
    expect(buildGrid(form, { ...DEFAULT_GRID_LISTS, fast: "2,3,4,5,6,7,8,9,10,11,12,13,14" }).error).toMatch(/limit is 25/);
  });
});

it("describes only the settings the strategy uses", () => {
  const params = { fast_window: 5, slow_window: 30, band_window: 20, band_std: 2 } as StrategyParams;
  expect(describeParams("sma_crossover", params)).toBe("SMA 5 / 30");
  expect(describeParams("bollinger_breakout", params)).toBe("Bands 20, 2σ");
});
