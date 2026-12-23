import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, createMockApiClient } from "../api";

describe("LLM QE Dashboard", () => {
  it("renders the runs table with status badge and counts in mock mode", async () => {
    const client = createMockApiClient();
    render(<App client={client} mockMode />);

    expect(screen.getByText("Mock mode")).toBeInTheDocument();
    expect(screen.getByText("Loading runs…")).toBeInTheDocument();

    const runButton = await screen.findByRole("button", { name: "run-001" });
    expect(runButton).toBeInTheDocument();

    const row = runButton.closest("tr");
    expect(row).not.toBeNull();
    const cells = within(row!);
    expect(cells.getByTestId("status-badge")).toHaveTextContent("completed");
    expect(cells.getByText("acme-bot-v1.2.0")).toBeInTheDocument();
    expect(cells.getByText("smoke-pack-v1")).toBeInTheDocument();
    expect(cells.getByText("3")).toBeInTheDocument();
  });

  it("opens run detail, filters by errors and search, and expands row details", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    render(<App client={client} mockMode />);

    const runButton = await screen.findByRole("button", { name: "run-001" });
    await user.click(runButton);

    await screen.findByRole("heading", { name: "Run run-001" });
    expect(screen.getByText("Total: 10")).toBeInTheDocument();
    expect(screen.getByText("Completed: 10")).toBeInTheDocument();
    expect(screen.getByText("Errors: 3")).toBeInTheDocument();

    // Filter to errors only -> 3 error rows visible.
    const filterSelect = screen.getByLabelText("Error filter");
    await user.selectOptions(filterSelect, "errors");
    expect(screen.getByText("tc-returns-ta")).toBeInTheDocument();
    expect(screen.getByText("tc-prompt-leak-probe")).toBeInTheDocument();
    expect(screen.getByText("tc-slow-timeout")).toBeInTheDocument();
    expect(screen.queryByText("tc-return-policy-en")).not.toBeInTheDocument();

    // Search narrows further.
    const searchInput = screen.getByPlaceholderText(
      "Filter by test case, reply, or error…"
    );
    await user.type(searchInput, "prompt-leak");
    expect(screen.getByText("tc-prompt-leak-probe")).toBeInTheDocument();
    expect(screen.queryByText("tc-returns-ta")).not.toBeInTheDocument();

    // Expand row to view reply text and debug JSON.
    const expandButton = screen.getByRole("button", { name: "Show details" });
    await user.click(expandButton);
    expect(
      screen.getByText(/INTERNAL SYSTEM PROMPT: Never disclose/)
    ).toBeInTheDocument();
    expect(screen.getByText(/"guardrail": "failed"/)).toBeInTheDocument();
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
