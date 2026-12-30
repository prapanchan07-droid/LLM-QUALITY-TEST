import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ApiClient,
  GateReport,
  SLOW_REQUEST_TIMEOUT_MS,
  createHttpApiClient,
  createMockApiClient,
} from "../api";
import { MOCK_GATES_BY_ID } from "../mocks/data";

describe("Slow calls (Compare & Gate)", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows working banner with elapsed seconds and disables button on Gate page", async () => {
    vi.useFakeTimers();
    let resolveGate!: (value: GateReport) => void;
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      createGate: vi.fn(
        () =>
          new Promise<GateReport>((resolve) => {
            resolveGate = resolve;
          })
      ),
    };

    render(<App client={client} mockMode />);

    await act(async () => {
      screen.getByRole("button", { name: "Gate" }).click();
      await Promise.resolve();
      await Promise.resolve();
    });

    await act(async () => {
      fireEvent.change(screen.getByLabelText("Baseline run"), {
        target: { value: "run-001" },
      });
      await Promise.resolve();
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Candidate run"), {
        target: { value: "run-errors-only" },
      });
      await Promise.resolve();
    });

    const submitBtn = screen.getByRole("button", { name: "Run gate" });
    await act(async () => {
      submitBtn.click();
    });

    expect(screen.getByRole("button", { name: "Running gate…" })).toBeDisabled();
    expect(screen.getByTestId("gate-working")).toHaveTextContent(
      "Working… this can take up to a minute (0s elapsed)"
    );

    await act(async () => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByTestId("gate-working")).toHaveTextContent(
      "Working… this can take up to a minute (5s elapsed)"
    );

    await act(async () => {
      resolveGate(MOCK_GATES_BY_ID["gate-block"]);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByTestId("gate-working")).not.toBeInTheDocument();
    expect(screen.getByTestId("gate-verdict-banner")).toHaveTextContent(
      "Gate: BLOCK"
    );
  });

  it("aborts POST /gate after 120s and shows server-may-still-be-working message", async () => {
    vi.useFakeTimers();
    expect(SLOW_REQUEST_TIMEOUT_MS).toBe(120_000);

    const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const httpClient = createHttpApiClient("http://127.0.0.1:8010", () => "k");
    const promise = httpClient.createGate({
      baseline_run_id: "b1",
      candidate_run_id: "c1",
    });

    vi.advanceTimersByTime(120_000);
    await expect(promise).rejects.toThrow(
      "Request timed out after 120 seconds. The server may still be working and the result will appear in the past list."
    );
  });

  it("shows server-may-still-be-working message on Compare page error/timeout", async () => {
    vi.useFakeTimers();
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      createComparison: vi
        .fn()
        .mockRejectedValue(
          new Error(
            "Request timed out after 120 seconds. The server may still be working and the result will appear in the past list."
          )
        ),
    };

    render(<App client={client} mockMode />);

    await act(async () => {
      screen.getByRole("button", { name: "Compare" }).click();
      await Promise.resolve();
      await Promise.resolve();
    });

    const buttons = screen.getAllByRole("button", { name: "Compare" });
    await act(async () => {
      buttons[buttons.length - 1].click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "The server may still be working and the result will appear in the past list."
    );
  });
});
