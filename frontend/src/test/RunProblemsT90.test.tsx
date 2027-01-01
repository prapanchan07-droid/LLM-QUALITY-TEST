import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { RunDetailPage } from "../components/RunDetailPage";
import { RunsPage } from "../components/RunsPage";

const limited = {
  error: "HTTP 502",
  reason: "The chatbot says that it gets too many requests",
  detail: "Groq API returned HTTP 429.",
  count: 3,
  asked_again: 3,
  rate_limited: true,
};

async function clientFor(overrides: Record<string, unknown>) {
  const base = createMockApiClient();
  const run = await base.getRun("run-001");
  return {
    ...base,
    getRun: vi.fn().mockResolvedValue({
      ...run,
      status: "completed",
      incomplete: false,
      ...overrides,
    }),
    continueRun: vi
      .fn()
      .mockResolvedValue({ id: "run-001", status: "pending", missing: 3 }),
  };
}

function open(client: Awaited<ReturnType<typeof clientFor>>) {
  render(<RunDetailPage client={client} runId="run-001" onBack={() => {}} />);
}

describe("failed replies of a run (T90)", () => {
  it("offers to retry them, says how many will be sent and asks for Evaluate", async () => {
    const client = await clientFor({
      to_ask: 3,
      to_retry: 3,
      problems: [limited],
    });
    open(client);

    const button = await screen.findByRole("button", {
      name: "Retry failed replies (3)",
    });
    expect(screen.getByTestId("retry-note")).toHaveTextContent(
      "3 messages will be sent to the chatbot"
    );
    expect(
      screen.queryByRole("button", { name: "Continue" })
    ).not.toBeInTheDocument();
    const box = screen.getByTestId("run-problems");
    expect(box).toHaveTextContent("3 × HTTP 502");
    expect(box).toHaveTextContent("too many requests");
    expect(box).toHaveTextContent("It said: “Groq API returned HTTP 429.”");

    fireEvent.click(button);

    await waitFor(() => expect(client.continueRun).toHaveBeenCalledWith("run-001"));
    expect(await screen.findByTestId("continue-message")).toHaveTextContent(
      "Retrying 3 failed replies. When the run finishes, press Evaluate again."
    );
  });

  it("offers no retry for errors that are the chatbot's own answers", async () => {
    const client = await clientFor({
      to_ask: 0,
      to_retry: 0,
      problems: [
        {
          error: "timeout after 30s",
          reason: "The chatbot did not answer in time",
          count: 1,
          asked_again: 0,
        },
      ],
    });
    open(client);

    expect(await screen.findByTestId("run-problems")).toHaveTextContent(
      "are not asked again"
    );
    expect(
      screen.queryByRole("button", { name: /Retry failed replies/ })
    ).not.toBeInTheDocument();
  });

  it("explains failures while the run is still going", async () => {
    const client = await clientFor({ status: "running", problems: [limited] });
    open(client);

    const box = await screen.findByTestId("run-problems");
    expect(box).toHaveTextContent("Replies that failed so far");
    expect(box).toHaveTextContent("too many requests");
    expect(box).not.toHaveTextContent("can be asked again");
  });

  it("says how many messages Continue will send", async () => {
    const client = await clientFor({
      status: "failed",
      incomplete: true,
      error: "Daily message limit reached",
      to_ask: 7,
      to_retry: 0,
    });
    open(client);

    expect(await screen.findByTestId("run-stopped-reason")).toHaveTextContent(
      "7 messages will be sent. Stopped because: Daily message limit reached"
    );
  });

  it("asks for a new evaluation when replies have no scores", async () => {
    const client = await clientFor({ to_ask: 0, to_retry: 0, problems: [] });
    const summary = await client.getRunSummary("run-001");
    open({
      ...client,
      getRunSummary: vi.fn().mockResolvedValue({
        ...summary,
        evaluated: false,
        evaluation_status: null,
      }),
      getRunScores: vi.fn().mockResolvedValue([
        {
          result_id: "r1",
          metric: "availability",
          passed: true,
          judge: "rule",
          rationale: "the app answered",
        },
      ]),
    });

    expect(await screen.findByTestId("evaluate-again-note")).toHaveTextContent(
      "Press Evaluate"
    );
  });

  it("shows the reason of a failed run in the list", async () => {
    const base = createMockApiClient();
    const run = await base.getRun("run-001");
    const client = {
      ...base,
      listRuns: vi.fn().mockResolvedValue([
        { ...run, status: "failed", error: "stopped early: rate limit" },
      ]),
    };

    render(<RunsPage client={client} onSelectRun={() => {}} />);

    expect(await screen.findByTestId("run-error-run-001")).toHaveTextContent(
      "stopped early: rate limit"
    );
  });
});
