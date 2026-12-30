import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ADMIN_KEY_STORAGE_KEY,
  ApiClient,
  ApiError,
  createHttpApiClient,
  createMockApiClient,
  saveAdminKey,
} from "../api";
import { MOCK_RESULTS_BY_RUN, MOCK_RUNS, MOCK_SUMMARIES_BY_RUN } from "../mocks/data";

describe("Admin key, Run health, and Gate page", () => {
  afterEach(() => {
    cleanup();
    saveAdminKey("");
    window.sessionStorage?.clear();
    window.localStorage?.clear();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("sends Authorization Bearer header and stores key in sessionStorage only", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => [],
    });
    vi.stubGlobal("fetch", fetchMock);

    saveAdminKey("secret-test-key");
    expect(window.sessionStorage.getItem(ADMIN_KEY_STORAGE_KEY)).toBe(
      "secret-test-key"
    );
    expect(
      window.localStorage?.getItem(ADMIN_KEY_STORAGE_KEY) ?? null
    ).toBeNull();

    const client = createHttpApiClient("http://127.0.0.1:8010");
    await client.listRuns();

    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8010/runs",
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: "Bearer secret-test-key",
        }),
      })
    );
  });

  it("shows 'Enter the admin key' on 401 and renders header input in live mode", async () => {
    const user = userEvent.setup();
    const client: ApiClient = {
      ...createMockApiClient(),
      listRuns: vi
        .fn()
        .mockRejectedValue(new ApiError("Unauthorized", 401)),
    };
    render(<App client={client} mockMode={false} />);

    expect(screen.getByLabelText("Admin key")).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter the admin key"
    );

    await user.type(screen.getByLabelText("Admin key"), "typed-key");
    expect(window.sessionStorage.getItem(ADMIN_KEY_STORAGE_KEY)).toBe(
      "typed-key"
    );
    expect(
      window.localStorage?.getItem(ADMIN_KEY_STORAGE_KEY) ?? null
    ).toBeNull();
  });

  it("shows incomplete badge, expected_results, evaluation_status and evaluation_error", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await screen.findByRole("button", { name: "run-errors-only" });
    expect(
      screen.getByTestId("incomplete-badge-run-errors-only")
    ).toHaveTextContent("incomplete");
    expect(screen.getByText("/ 10 expected")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "run-errors-only" }));
    expect(await screen.findByTestId("run-incomplete-badge")).toHaveTextContent(
      "incomplete"
    );
    expect(screen.getByTestId("evaluation-status")).toHaveTextContent("failed");
    expect(screen.getByTestId("evaluation-status")).toHaveTextContent(
      "OperationalError"
    );
  });

  it("polls every 5 seconds while running and stops when finished", async () => {
    vi.useFakeTimers();
    const runningRun = { ...MOCK_RUNS[0], status: "running" as const };
    const doneRun = { ...MOCK_RUNS[0], status: "completed" as const };
    const runningSummary = {
      ...MOCK_SUMMARIES_BY_RUN["run-001"],
      evaluation_status: "running" as const,
      evaluation_error: null,
    };
    const doneSummary = {
      ...MOCK_SUMMARIES_BY_RUN["run-001"],
      evaluation_status: "done" as const,
      evaluation_error: null,
    };

    const getRun = vi
      .fn()
      .mockResolvedValueOnce(runningRun)
      .mockResolvedValue(doneRun);
    const getRunSummary = vi
      .fn()
      .mockResolvedValueOnce(runningSummary)
      .mockResolvedValue(doneSummary);
    const getRunResults = vi
      .fn()
      .mockResolvedValue(MOCK_RESULTS_BY_RUN["run-001"]);
    const getRunScores = vi.fn().mockResolvedValue([]);

    const client: ApiClient = {
      ...createMockApiClient(),
      listRuns: vi.fn().mockResolvedValue([runningRun]),
      getRun,
      getRunSummary,
      getRunResults,
      getRunScores,
    };

    const { getByRole } = render(<App client={client} mockMode />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    act(() => {
      getByRole("button", { name: "run-001" }).click();
    });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(getRunSummary).toHaveBeenCalledTimes(1);

    // Advance 4s: should NOT have polled yet (must never poll faster than 5s).
    await act(async () => {
      vi.advanceTimersByTime(4000);
    });
    expect(getRunSummary).toHaveBeenCalledTimes(1);

    // Advance to 5s: polls once and transitions to done.
    await act(async () => {
      vi.advanceTimersByTime(1000);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(getRunSummary).toHaveBeenCalledTimes(2);

    // Advance another 10s: polling must have stopped.
    await act(async () => {
      vi.advanceTimersByTime(10000);
    });
    expect(getRunSummary).toHaveBeenCalledTimes(2);
  });

  it("renders Gate page block and pass verdicts with plain-word reasons and reused comparison table", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Gate" }));
    await user.click(await screen.findByRole("button", { name: "gate-blo" }));

    const banner = await screen.findByTestId("gate-verdict-banner");
    expect(banner).toHaveTextContent("Gate: BLOCK");
    expect(banner).toHaveClass("gate-banner-block");
    expect(screen.getByTestId("gate-row-gate-blo" + "ck")).toHaveClass(
      "row-selected"
    );

    const reasons = screen.getByTestId("gate-reasons");
    expect(reasons).toHaveTextContent("Gated metric regressed");
    expect(reasons).toHaveTextContent("(contains)");
    expect(reasons).toHaveTextContent(
      "New flaky cases appeared in the candidate run"
    );

    expect(screen.getByTestId("gate-warnings")).toHaveTextContent(
      "only one run has judge verdicts"
    );
    expect(screen.getByTestId("compare-metric-contains")).toBeInTheDocument();
    expect(screen.getByTestId("root-cause-grew-most")).toHaveTextContent(
      "Grew most: Missing fact"
    );
    expect(screen.getByTestId("root-causes-cases-table")).toHaveTextContent(
      "Wrong language"
    );
    expect(screen.getByTestId("judge-models-diff")).toHaveTextContent(
      "baseline gemini:gemini-3.6-flash, candidate none"
    );

    await user.click(screen.getByRole("button", { name: "gate-pas" }));
    await waitFor(() => {
      expect(screen.getByTestId("gate-verdict-banner")).toHaveTextContent(
        "Gate: PASS"
      );
    });
    expect(screen.getByTestId("gate-verdict-banner")).toHaveClass(
      "gate-banner-pass"
    );
  });

  it("handles empty gate list and runs a new gate", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const listGates = vi.spyOn(base, "listGates").mockResolvedValueOnce([]);
    const createGate = vi.spyOn(base, "createGate");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Gate" }));
    expect(await screen.findByText("No gate runs yet.")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Baseline run"), "run-001");
    await user.selectOptions(
      screen.getByLabelText("Candidate run"),
      "run-errors-only"
    );
    await user.click(screen.getByRole("button", { name: "Run gate" }));
    expect(createGate).toHaveBeenCalledTimes(1);
    expect(listGates).toHaveBeenCalled();
    expect(
      await screen.findByTestId("gate-verdict-banner")
    ).toBeInTheDocument();
  });
});
