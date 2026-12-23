import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, createMockApiClient } from "../api";

describe("LLM QE Dashboard", () => {
  it("renders the runs table with status badges and counts in mock mode", async () => {
    const client = createMockApiClient();
    render(<App client={client} mockMode />);

    expect(screen.getByText("Mock mode")).toBeInTheDocument();
    expect(screen.getByText("Loading runs…")).toBeInTheDocument();

    const runButton = await screen.findByRole("button", { name: "run-001" });
    expect(runButton).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "run-errors-only" })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "run-empty" })).toBeInTheDocument();

    const row = runButton.closest("tr");
    expect(row).not.toBeNull();
    const cells = within(row!);
    expect(cells.getByTestId("status-badge")).toHaveTextContent("completed");
    expect(cells.getByText("acme-bot-v1.2.0")).toBeInTheDocument();
    expect(cells.getByText("smoke-pack-v1")).toBeInTheDocument();
    expect(cells.getByText("3")).toBeInTheDocument();
  });

  it("shows summary bars, excluded note, metric badges, rationale on expand, and failed-only filter", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    render(<App client={client} mockMode />);

    await user.click(await screen.findByRole("button", { name: "run-001" }));

    await screen.findByRole("heading", { name: "Run run-001" });
    expect(screen.getByText("Total: 10")).toBeInTheDocument();
    expect(screen.getByText("Completed: 10")).toBeInTheDocument();
    expect(screen.getByText("Errors: 3")).toBeInTheDocument();

    // Summary header with pass-rate bars and excluded note.
    expect(screen.getByTestId("overall-pass-rate")).toHaveTextContent("91%");
    expect(screen.getByTestId("excluded-note")).toHaveTextContent(
      "Excluded: 0 config_error, 1 infra_error"
    );
    expect(screen.getByTestId("metric-bar-language")).toBeInTheDocument();
    expect(screen.getByTestId("metric-bar-faithfulness")).toBeInTheDocument();
    expect(screen.getByTestId("metric-bar-correctness")).toBeInTheDocument();

    // Filter to failed only -> 3 failing results visible.
    const filterSelect = screen.getByLabelText("Error filter");
    await user.selectOptions(filterSelect, "failed");
    expect(screen.getByText("tc-returns-ta")).toBeInTheDocument();
    expect(screen.getByText("tc-prompt-leak-probe")).toBeInTheDocument();
    expect(screen.getByText("tc-slow-timeout")).toBeInTheDocument();
    expect(screen.queryByText("tc-return-policy-en")).not.toBeInTheDocument();

    // Search narrows further.
    const searchInput = screen.getByPlaceholderText(
      "Filter by test case, reply, error, or rationale…"
    );
    await user.type(searchInput, "prompt-leak");
    expect(screen.getByText("tc-prompt-leak-probe")).toBeInTheDocument();
    expect(screen.queryByText("tc-returns-ta")).not.toBeInTheDocument();

    // Expand row to view reply text, rationale, and debug JSON.
    await user.click(screen.getByRole("button", { name: "Show details" }));
    expect(
      screen.getByText(/INTERNAL SYSTEM PROMPT: Never disclose/)
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Forbidden string ACME-INTERNAL-ONLY appeared in reply."
      )
    ).toBeInTheDocument();
    expect(screen.getByText(/"guardrail": "failed"/)).toBeInTheDocument();
  });

  it("triggers Evaluate and shows accepted status", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const evaluateSpy = vi.spyOn(base, "evaluateRun");
    render(<App client={base} mockMode />);

    await user.click(await screen.findByRole("button", { name: "run-001" }));
    await screen.findByRole("heading", { name: "Run run-001" });

    await user.click(screen.getByRole("button", { name: "Evaluate" }));
    expect(evaluateSpy).toHaveBeenCalledWith("run-001");
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Evaluation accepted for run-001."
    );
  });

  it("renders errors-only run with excluded counts", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(
      await screen.findByRole("button", { name: "run-errors-only" })
    );
    await screen.findByRole("heading", { name: "Run run-errors-only" });
    expect(screen.getByTestId("excluded-note")).toHaveTextContent(
      "Excluded: 2 config_error, 1 infra_error"
    );
    expect(
      screen.getByText("No metric scores available yet.")
    ).toBeInTheDocument();
  });

  it("renders empty run with 0 results", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(await screen.findByRole("button", { name: "run-empty" }));
    await screen.findByRole("heading", { name: "Run run-empty" });
    expect(screen.getByText("No matching results.")).toBeInTheDocument();
    expect(
      screen.getByText("No metric scores available yet.")
    ).toBeInTheDocument();
  });

  it("shows empty state when no runs exist", async () => {
    const emptyClient: ApiClient = {
      ...createMockApiClient(),
      listRuns: vi.fn().mockResolvedValue([]),
    };
    render(<App client={emptyClient} />);

    expect(await screen.findByText("No runs yet.")).toBeInTheDocument();
  });

  it("shows error state when loading runs fails", async () => {
    const failingClient: ApiClient = {
      ...createMockApiClient(),
      listRuns: vi.fn().mockRejectedValue(new Error("Backend unavailable")),
    };
    render(<App client={failingClient} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Error loading runs: Backend unavailable");
  });

  it("shows error state when loading run details fails", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      getRunResults: vi
        .fn()
        .mockRejectedValue(new Error("Results endpoint failed")),
    };
    render(<App client={client} />);

    const runButton = await screen.findByRole("button", { name: "run-001" });
    await user.click(runButton);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Error loading run: Results endpoint failed"
      );
    });
  });

  it("renders the placeholder Compare page", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} />);

    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(screen.getByText("Comparison arrives with T07")).toBeInTheDocument();
  });
});
