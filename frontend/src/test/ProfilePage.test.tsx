import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ApiClient,
  ComparisonReport,
  ROOT_CAUSE_NAMES,
  createMockApiClient,
} from "../api";
import { MOCK_COMPARISONS_BY_ID } from "../mocks/data";

describe("T18b: Profile page and new code labels", () => {
  it("renders 3-step profile flow, privacy warning, discovery estimate, problem-first facts with quick value input, and Confirm all", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const confirmSpy = vi.spyOn(base, "confirmAppProfile");
    const updateFactSpy = vi.spyOn(base, "updateAppFact");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Profile" }));

    expect(await screen.findByTestId("profile-privacy-warning")).toHaveTextContent(
      "Only synthetic or public documents. They go to a free-tier LLM provider that may keep them."
    );
    expect(screen.getByTestId("confirm-explanation")).toHaveTextContent(
      "Only confirmed facts can make a reply wrong"
    );
    expect(await screen.findByTestId("discovery-estimate")).toHaveTextContent(
      "30"
    );

    // Suggestions card with Take over button.
    expect(screen.getByTestId("profile-suggestions")).toHaveTextContent(
      "Acme Store support assistant"
    );
    await user.click(
      screen.getByRole("button", { name: "Take over suggestions" })
    );
    expect(confirmSpy).toHaveBeenCalledWith(expect.any(String), { about: true });

    // Facts with a problem come first and have a quick-value input.
    const cards = screen.getAllByTestId(/^fact-card-/);
    expect(cards[0]).toHaveAttribute("data-testid", "fact-card-fact-2");
    expect(
      within(cards[0]).getByTestId("fact-problem-fact-2")
    ).toHaveTextContent("no value is required");

    const quickInput = within(cards[0]).getByPlaceholderText(
      /Add missing required value/
    );
    await user.type(quickInput, "support@acme.test");
    await user.click(within(cards[0]).getByRole("button", { name: "Add value" }));
    expect(updateFactSpy).toHaveBeenCalledWith(
      expect.any(String),
      "fact-2",
      expect.objectContaining({ required: ["support@acme.test"] })
    );

    // Confirm all without a problem shows left_out.
    await user.click(
      screen.getByRole("button", { name: "Confirm all without a problem" })
    );
    expect(await screen.findByTestId("confirm-left-out")).toHaveTextContent(
      "How do I contact support?"
    );
  });

  it("shows profile facts count on GenerateSuitePage and allows submitting without seed file", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const genSpy = vi.spyOn(base, "generateSuite");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Generate suite" }));

    expect(await screen.findByTestId("profile-facts-count")).toHaveTextContent(
      "1 confirmed, 1 not confirmed"
    );
    const buttons = screen.getAllByRole("button", { name: "Generate suite" });
    await user.click(buttons[buttons.length - 1]);
    expect(genSpy).toHaveBeenCalled();
  });

  it("renders same_answer, off_topic_answer, unsteady_answer, and changed_answers warning", async () => {
    const user = userEvent.setup();
    expect(ROOT_CAUSE_NAMES.off_topic_answer).toBe(
      "Answered an off-topic question"
    );
    expect(ROOT_CAUSE_NAMES.unsteady_answer).toBe("Contradicts itself");

    const cmp: ComparisonReport = {
      ...MOCK_COMPARISONS_BY_ID["cmp-no-change"],
      id: "cmp-t18b",
      metrics: {
        same_answer: {
          ...MOCK_COMPARISONS_BY_ID["cmp-no-change"].metrics.contains,
          verdict: "no_change",
        },
      },
      single_failures: {
        broken_facts: [],
        forbidden_phrases: [],
        built_in_phrases: [],
        changed_answers: [
          { test_case_id: "tc-unconf-1", question: "When are you open?" },
        ],
      },
      root_causes: {
        baseline: { off_topic_answer: 0, unsteady_answer: 0 },
        candidate: { off_topic_answer: 1, unsteady_answer: 2 },
        change: { off_topic_answer: 1, unsteady_answer: 2 },
        grew_most: "unsteady_answer",
        cases: [],
      },
    };
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listComparisons: vi.fn().mockResolvedValue([
        {
          id: cmp.id,
          created_at: cmp.created_at,
          baseline_run_id: cmp.baseline_run_id,
          candidate_run_id: cmp.candidate_run_id,
          verdict: "no_change",
        },
      ]),
      getComparison: vi.fn().mockResolvedValue(cmp),
    };

    render(<App client={client} mockMode />);
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(await screen.findByRole("button", { name: "cmp-t18b" }));

    expect(
      await screen.findByTestId("compare-metric-same_answer")
    ).toHaveTextContent("Same answer each time");
    expect(screen.getByTestId("changed-answers-warning")).toHaveTextContent(
      "Answer changed, not confirmed"
    );
    expect(
      screen.getByTestId("root-cause-row-off_topic_answer")
    ).toHaveTextContent("Answered an off-topic question");
    expect(
      screen.getByTestId("root-cause-row-unsteady_answer")
    ).toHaveTextContent("Contradicts itself");
  });

  it("renders expected.same_answer and expected.must_not_answer on Cases page", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    vi.spyOn(base, "listSuiteCases").mockResolvedValue({
      total: 1,
      limit: 20,
      offset: 0,
      cases: [
        {
          id: "case-t18b-1",
          category: "refusal",
          group: "g1",
          input: { message: "What is the capital of Australia?" },
          expected: {
            language: "en",
            must_not_answer: ["Canberra"],
            same_answer: true,
          },
          excluded: false,
          suspect_reason: null,
        },
      ],
    });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Cases" }));
    const row = await screen.findByTestId("case-row-case-t18b-1");
    expect(row).toHaveTextContent("Must not answer with: Canberra");
    expect(row).toHaveTextContent("Same answer each time");
  });
});
