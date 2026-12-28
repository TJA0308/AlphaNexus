import { ASSET_ASSUMPTION, assetScopeWarning } from "../lib/assets";

// Shown beside results: a warning for symbols the assumptions clearly do not
// fit, and a quiet reminder otherwise.
export function AssetNote({ ticker }: { ticker: string }) {
  const warning = assetScopeWarning(ticker);
  return warning
    ? <div className="alert-banner asset-note">{warning}</div>
    : <p className="muted">{ASSET_ASSUMPTION}</p>;
}
