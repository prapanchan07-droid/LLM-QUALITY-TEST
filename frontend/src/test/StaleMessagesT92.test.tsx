import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient, type Run } from "../api";
import { RunDetailPage } from "../components/RunDetailPage";

async function open(after: Partial<Run>, evaluation: "done" | null = null) {
  const base = createMockApiClient();
  const run = await base.getRun("run-001");
  const summary = await base.getRunSummary("run-001");
  const before: Run = {
    ...run,
    status: "failed",
    incomplete: true,
    to_ask: 39,
    finished_at: "2027-01-02T10:00:00Z",
  };
  let continued = false;
  let evaluated = false;
  const client = {
    ...base,
    getRun: vi.fn(async () => (continued ? { ...before, ...after } : before)),
    getRunSummary: vi.fn(async () => ({
      ...summary,
      evaluation_status: evaluated ? evaluation : null,
    })),
    continueRun: vi.fn(async () => {
      continued = true;
      return { id: "run-001", status: "pending" as const, missing: 39 };
    }),
    evaluateRun: vi.fn(async () => {
      evaluated = true;
      return { id: "run-001", judge: false };
    }),
  };
  render(<RunDetailPage client={client} runId="run-001" onBack={() => {}} />);
  return userEvent.setup();
}

describe("stale status messages (T92)", () => {
  it("shows the queued message while the run goes on", async () => {
    const user = await open({ status: "running", finished_at: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByTestId("continue-message")).toHaveTextContent(
      "39 missing questions queued"
    );
  });

  it("drops it once the continued run has finished", async () => {
    const user = await open({
      status: "completed",
      incomplete: false,
      to_ask: 0,
      finished_at: "2027-01-02T10:09:00Z",
    });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument()
    );
    expect(screen.queryByTestId("continue-message")).not.toBeInTheDocument();
  });

  it("no longer says that an evaluation is queued once it is done", async () => {
    const user = await open({}, "done");
    await user.click(await screen.findByRole("button", { name: "Evaluate" }));
    expect(await screen.findByText("Evaluation finished.")).toBeInTheDocument();
    expect(screen.queryByText(/Evaluation queued/)).not.toBeInTheDocument();
  });
});
