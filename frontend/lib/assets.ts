// The engine annualizes on US equity sessions and the dashboard formats money
// as US dollars. Other symbols still run, so say so next to their results.
export const ASSET_ASSUMPTION =
  "Sharpe assumes US equity sessions (252 days a year) and money is shown in US dollars.";

// Yahoo symbol shapes that are clearly something else. This reads only the
// symbol, so it cannot catch every case (a foreign index such as ^N225, say).
const OTHER_MARKETS: [RegExp, string][] = [
  [/-(USD|USDT|USDC|EUR|GBP|JPY|CAD|AUD|INR|BTC|ETH)$/, "a crypto pair, which trades every day"],
  [/=X$/, "a currency pair"],
  [/=F$/, "a futures contract"],
  [/\.[A-Z]{1,4}$/, "a listing outside the US"],
];

export function assetScopeWarning(ticker: string): string | null {
  const match = OTHER_MARKETS.find(([pattern]) => pattern.test(ticker.toUpperCase()));
  if (!match) return null;
  return `${ticker.toUpperCase()} looks like ${match[1]}. ${ASSET_ASSUMPTION} `
    + "Treat its Sharpe ratio and any currency amounts as unreliable.";
}
