import type {
  BacktestRequest,
  BacktestResponse,
  ReplayResponse,
  RunSummary,
  SavedExperiment,
  WalkForwardRequest,
  WalkForwardResponse,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "https://alphanexus-api.onrender.com";

// Render's free tier sleeps when idle, and waking it has been measured at over
// 40s. The timeout leaves room for a slow wake rather than failing just before
// the server answers.
const REQUEST_TIMEOUT_MS = 90_000;

type ValidationIssue = { loc?: (string | number)[]; msg?: string };

// FastAPI returns `detail` as a string for errors we raise ourselves, but as a
// list of issues for request-validation failures (422). Rendering that list
// directly would crash React, so both shapes are reduced to one message.
export function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail) return detail;

  if (Array.isArray(detail) && detail.length > 0) {
    return (detail as ValidationIssue[])
      .map((issue) => {
        const field = issue.loc?.filter((part) => part !== "body").join(".");
        return field ? `${field}: ${issue.msg}` : issue.msg;
      })
      .filter(Boolean)
      .join("; ");
  }

  return `Request failed with status ${status}.`;
}

// The timer stays armed until the body has been read: fetch resolves as soon as
// the headers arrive, and a stalled body would otherwise hang forever.
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const timedOut = "The API request timed out. The server may be waking up; try again in a moment.";

  let status: number;
  let detail: unknown;
  try {
    const response = await fetch(`${API_BASE}${path}`, { ...init, signal: controller.signal });
    if (response.ok) return (await response.json()) as T;
    status = response.status;
    detail = (await response.json().catch(() => null))?.detail;
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw new Error(timedOut);
    // Only parsing a successful response's body can reach here with this type.
    if (error instanceof SyntaxError) throw new Error("The API returned an unreadable response.");
    throw new Error("Could not reach the API. Check NEXT_PUBLIC_API_BASE_URL and the server's CORS settings.");
  } finally {
    clearTimeout(timeout);
  }

  // An error body cut off by the timeout is caught above and leaves no detail.
  if (controller.signal.aborted) throw new Error(timedOut);
  throw new Error(errorMessage(detail, status));
}

// `save: false` runs the backtest without recording it in the shared history.
export function runBacktest(body: BacktestRequest, { save = true }: { save?: boolean } = {}) {
  return request<BacktestResponse>(save ? "/backtests" : "/backtests?save=false", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

type Job = {
  id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  result: WalkForwardResponse | null;
  error: string | null;
};

const POLL_MS = 1_000;
const MAX_POLLS = 300;

// Walk-forward can take a while, so it runs as a background job: submit it,
// then ask for its status until it finishes.
export async function runWalkForward(body: WalkForwardRequest): Promise<WalkForwardResponse> {
  let job = await request<Job>("/walk-forward/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  for (let poll = 0; poll < MAX_POLLS; poll += 1) {
    if (job.status === "succeeded" && job.result) return job.result;
    if (job.status === "failed") throw new Error(job.error ?? "Walk-forward failed.");
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    job = await request<Job>(`/jobs/${job.id}`);
  }
  throw new Error("Walk-forward is still running after several minutes. Try a smaller date range.");
}

export function fetchRuns(limit = 20) {
  return request<RunSummary[]>(`/backtests?limit=${limit}`);
}

export function fetchExperiment(id: number) {
  return request<SavedExperiment>(`/backtests/${id}`);
}

export function replayExperiment(id: number) {
  return request<ReplayResponse>(`/backtests/${id}/replay`, { method: "POST" });
}
