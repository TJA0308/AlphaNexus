import { describe, expect, it } from "vitest";

import { assetScopeWarning } from "./assets";

describe("assetScopeWarning", () => {
  it.each([
    ["BTC-USD", "crypto pair"],
    ["eurusd=x", "currency pair"],
    ["CL=F", "futures contract"],
    ["RELIANCE.NS", "outside the US"],
    ["7203.T", "outside the US"],
  ])("flags %s", (ticker, kind) => {
    expect(assetScopeWarning(ticker)).toContain(kind);
  });

  it.each(["AAPL", "BRK-B", "SPY", "^GSPC"])("leaves %s alone", (ticker) => {
    expect(assetScopeWarning(ticker)).toBeNull();
  });
});
