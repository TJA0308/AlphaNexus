import { afterEach, describe, expect, it, vi } from "vitest";

import { errorMessage, fetchExperiment, fetchRuns, replayExperiment, runBacktest, runWalkForward } from "./api";
import type { BacktestRequest, WalkForwardRequest } from "./types";

const request: BacktestRequest = {
  ticker: "AAPL",
  start: "2024-01-01",
  end: "2024-12-31",
  interval: "1d",
  strategy: "sma_crossover",
  starting_cash: 10_000,
  fee_bps: 5,
  slippage_bps: 5,
  allocation: 1,
  fast_window: 17,
  slow_window: 50,
  rsi_window: 14,
  oversold: 30,
  overbought: 70,
  band_window: 20,
  band_std: 2,
};

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("errorMessage", () => {
  it("passes a string detail through unchanged", () => {
    expect(errorMessage("start date must be before end date", 400)).toBe("start date must be before end date");
  });

  it("flattens a FastAPI validation list into one readable message", () => {
    const detail = [
      { loc: ["body", "oversold"], msg: "Input should be greater than 0" },
      { loc: ["body", "allocation"], msg: "Input should be less than or equal to 1" },
    ];
    expect(errorMessage(detail, 422)).toBe(
      "oversold: Input should be greater than 0; allocation: Input should be less than or equal to 1",
    );
  });

  it("falls back to the status code when there is no usable detail", () => {
    expect(errorMessage(undefined, 500)).toBe("Request failed with status 500.");
    expect(errorMessage([], 422)).toBe("Request failed with status 422.");
  });
});

describe("runBacktest", () => {
  it("POSTs the request as JSON and returns the parsed body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ticker: "AAPL" }));
    vi.stubGlobal("fetch", fetchMock);

    const result = await runBacktest(request);

    expect(result).toEqual({ ticker: "AAPL" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/backtests$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual(request);
  });

  it("asks the API not to record the run when save is false", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    await runBacktest(request, { save: false });

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/backtests\?save=false$/);
  });

  it("surfaces the API's detail message on a 400", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(400, { detail: "not enough data" })));

    await expect(runBacktest(request)).rejects.toThrow("not enough data");
  });

  it("does not crash on a 422 whose detail is a list", async () => {
    const detail = [{ loc: ["body", "oversold"], msg: "Input should be greater than 0" }];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(422, { detail })));

    await expect(runBacktest(request)).rejects.toThrow("oversold: Input should be greater than 0");
  });

  it("copes with an error response that is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad Gateway", { status: 502 })));

    await expect(runBacktest(request)).rejects.toThrow("Request failed with status 502.");
  });

  it("reports a timeout distinctly from a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")));
    await expect(runBacktest(request)).rejects.toThrow(/timed out/);

    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(runBacktest(request)).rejects.toThrow(/Could not reach the API/);
  });
});

describe("runWalkForward", () => {
  const body = {} as WalkForwardRequest;
  const job = (status: string, rest: object = {}) => jsonResponse(200, { id: "j1", status, result: null, error: null, ...rest });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("submits a job and polls until the result is ready", async () => {
    vi.useFakeTimers();
    const result = { ticker: "AAPL" };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(job("queued"))
      .mockResolvedValueOnce(job("running"))
      .mockResolvedValueOnce(job("succeeded", { result }));
    vi.stubGlobal("fetch", fetchMock);

    const pending = runWalkForward(body);
    await vi.advanceTimersByTimeAsync(2_000);

    await expect(pending).resolves.toEqual(result);
    expect(fetchMock.mock.calls.map(([url]) => new URL(url).pathname)).toEqual([
      "/walk-forward/jobs",
      "/jobs/j1",
      "/jobs/j1",
    ]);
  });

  it("surfaces the reason a job failed", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(job("failed", { error: "not enough data" })));
    await expect(runWalkForward(body)).rejects.toThrow("not enough data");
  });
});

describe("fetchRuns", () => {
  it("requests the history with a limit", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, []));
    vi.stubGlobal("fetch", fetchMock);

    await expect(fetchRuns(5)).resolves.toEqual([]);
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/backtests\?limit=5$/);
  });
});

it("opens a saved experiment and requests a read-only replay without resubmitting settings", async () => {
  const fetchMock = vi.fn().mockImplementation(async () => jsonResponse(200, {}));
  vi.stubGlobal("fetch", fetchMock);
  await fetchExperiment(7);
  await replayExperiment(7);
  expect(fetchMock.mock.calls[0][0]).toMatch(/\/backtests\/7$/);
  expect(fetchMock.mock.calls[1][0]).toMatch(/\/backtests\/7\/replay$/);
  expect(fetchMock.mock.calls[1][1].method).toBe("POST");
  expect(fetchMock.mock.calls[1][1].body).toBeUndefined();
});

describe("timeout", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  // Headers arrive at once, then the body never finishes. Like real fetch, the
  // stream only errors if the request's signal is aborted.
  function stalledFetch(status: number) {
    return vi.fn().mockImplementation(async (_url: string, init: RequestInit) => new Response(
      new ReadableStream({
        start(controller) {
          init.signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")));
        },
      }),
      { status },
    ));
  }

  it.each([200, 502])("covers reading the body of a %i response", async (status) => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", stalledFetch(status));

    const outcome = expect(runBacktest(request)).rejects.toThrow(/timed out/);
    await vi.advanceTimersByTimeAsync(90_000);

    await outcome;
  });

  it("reports an unreadable success body", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 200 })));

    await expect(runBacktest(request)).rejects.toThrow(/unreadable response/);
  });
});
