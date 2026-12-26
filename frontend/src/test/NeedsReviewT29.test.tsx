import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ROOT_CAUSE_NAMES, createMockApiClient } from "../api";
import { ReportPage } from "../components/ReportPage";
import { RunDetailPage } from "../components/RunDetailPage";

describe("T29b: needs_review UI", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows Needs review note when summary.needs_review > 0 and renders needs_review score as a warning badge", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const summary = await base.getRunSummary("run-001");
    const scores = await base.getRunScores("run-001");
    const firstResultId = scores[0]?.result_id ?? "res-001";

    const client = {
      ...base,
      getRunSummary: vi.fn().mockResolvedValue({
        ...summary,
        needs_review: 2,
      }),
      getRunScores: vi.fn().mockResolvedValue([
        ...scores,
        {
          result_id: firstResultId,
          metric: "needs_review",
          value: 0,
          passed: false,
          judge: "rule",
          rationale: "Reply may deny '30 days'",
        },
      ]),
    };

    render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );
    const note = await screen.findByTestId("needs-review-note");
    expect(note).toHaveTextContent("Needs review");
    expect(note).toHaveTextContent("2");

    // Warning badge, not "needs_review: fail"
    const badge = screen.getByTitle("Needs review: read this reply");
    expect(badge).toHaveTextContent("Needs review");
    expect(badge.className).toContain("badge-incomplete");
    expect(badge.className).not.toContain("badge-failed");

    // Expand details and verify rationale badge is also a warning
    const showButtons = screen.getAllByRole("button", { name: "Show details" });
    await user.click(showButtons[0]);
    expect(screen.getByText("Reply may deny '30 days'")).toBeInTheDocument();
  });

  it("hides Needs review note on RunDetailPage when summary.needs_review is 0", async () => {
    const base = createMockApiClient();
    const summary = await base.getRunSummary("run-001");
    const client = {
      ...base,
      getRunSummary: vi.fn().mockResolvedValue({
        ...summary,
        needs_review: 0,
      }),
    };

    render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );
    await screen.findByRole("heading", { name: "Run run-001" });
    expect(screen.queryByTestId("needs-review-note")).not.toBeInTheDocument();
  });

  it("renders Needs review section on ReportPage with question, reply, reason, marked counts, and judge", async () => {
    const base = createMockApiClient();
    const baseReport = await base.getRunReport("run-001");
    const client = {
      ...base,
      getRunReport: vi.fn().mockResolvedValue({
        ...baseReport,
        headline: {
          ...baseReport.headline,
          needs_review: 3,
        },
        needs_review: [
          {
            test_case_id: "case-neg-1",
            question: "What is your return policy?",
            reply: "Returns are not available within 30 days.",
            reason: "negation near '30 days'",
            marked_replies: 2,
            replies: 3,
            judge: null,
          },
          {
            test_case_id: "case-neg-2",
            question: "Do you offer refunds?",
            reply: "We do not offer refunds after 7 days.",
            reason: "negation near '7 days'",
            marked_replies: 1,
            replies: 3,
            judge: "wrong" as const,
          },
        ],
      }),
    };

    render(
      <ReportPage client={client} runId="run-001" onBack={() => {}} />
    );
    const section = await screen.findByTestId("report-needs-review");
    expect(section).toHaveTextContent("Needs review (3 reply/replies)");
    expect(section).toHaveTextContent("What is your return policy?");
    expect(section).toHaveTextContent(
      "Returns are not available within 30 days."
    );
    expect(section).toHaveTextContent("negation near '30 days'");
    expect(section).toHaveTextContent("2 of 3");
    expect(section).toHaveTextContent("not asked");
    expect(section).toHaveTextContent("1 of 3");
    expect(section).toHaveTextContent("wrong");
  });

  it("maps needs_review root cause label to 'Needs review'", () => {
    expect(ROOT_CAUSE_NAMES.needs_review).toBe("Needs review");
  });
});
