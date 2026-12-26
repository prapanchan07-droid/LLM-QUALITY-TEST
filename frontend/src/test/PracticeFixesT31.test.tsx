import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { CasesPage } from "../components/CasesPage";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { RunDetailPage } from "../components/RunDetailPage";

describe("T31: practice fixes", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows 'checked by fixed rules only' when AI judge was not used, and 'awaiting a judge verdict' when judge was requested", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const summary = await base.getRunSummary("run-001");
    const scores = (await base.getRunScores("run-001")).filter(
      (s) => s.judge === "rule"
    );

    const rulesOnlyClient = {
      ...base,
      getRunSummary: vi.fn().mockResolvedValue({
        ...summary,
        unjudged: 5,
        evaluation_status: "done" as const,
      }),
      getRunScores: vi.fn().mockResolvedValue(scores),
      evaluateRun: vi.fn().mockResolvedValue({ id: "run-001", judge: true }),
    };

    render(
      <RunDetailPage
        client={rulesOnlyClient}
        runId="run-001"
        onBack={() => {}}
      />
    );

    expect(await screen.findByTestId("unjudged-note")).toHaveTextContent(
      "5 results checked by fixed rules only (AI judge was not used)"
    );

    // Request judge while evaluation is still running -> switches to awaiting wording.
    rulesOnlyClient.getRunSummary.mockResolvedValue({
      ...summary,
      unjudged: 5,
      evaluation_status: "running" as const,
    });
    await user.click(screen.getByLabelText(/Use LLM judge/));
    await user.click(
      screen.getByLabelText(
        "My replies are synthetic or public and may be sent to Gemini"
      )
    );
    await user.click(screen.getByRole("button", { name: "Evaluate" }));

    expect(await screen.findByTestId("unjudged-note")).toHaveTextContent(
      "5 results awaiting a judge verdict"
    );
  });

  it("shows the chatbot's actual suspect_reply next to suspect_reason on CasesPage", async () => {
    const client = createMockApiClient();
    render(<CasesPage client={client} />);

    const reply = await screen.findByTestId("case-suspect-reply-case-003");
    expect(reply).toHaveTextContent(
      "Chatbot reply: Returns are handled by our support desk."
    );
    const reply2 = screen.getByTestId("case-suspect-reply-case-004");
    expect(reply2).toHaveTextContent(
      "Chatbot reply: Sorry, I cannot help with that request."
    );
  });

  it("wraps long review text inside GenerateSuitePage without horizontal overflow", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    render(
      <GenerateSuitePage
        client={base}
      />
    );
    await screen.findByRole("option", { name: "Acme Store Mock Bot" });
    await user.type(
      screen.getByLabelText("Seed file text"),
      "## Facts\n### en\nQ: Hi?\nA: Hello."
    );
    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    const review = await screen.findByTestId("gen-review");
    const pre = review.querySelector("pre");
    expect(pre).not.toBeNull();
    expect(pre).toHaveStyle({
      whiteSpace: "pre-wrap",
      overflowWrap: "anywhere",
      maxWidth: "100%",
    });
  });
});
