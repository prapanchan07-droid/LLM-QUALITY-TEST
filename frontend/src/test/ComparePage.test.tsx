import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, ComparisonReport, createMockApiClient } from "../api";
import { MOCK_COMPARISONS_BY_ID } from "../mocks/data";

describe("ComparePage", () => {
  it("renders past comparisons, opens regression verdict, warnings, flaky cases, low-n flag, null metric, and latency note", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Compare" }));
    const openBtn = await screen.findByRole("button", {
      name: "cmp-regr",
    });
    await user.click(openBtn);

    const banner = await screen.findByTestId("verdict-banner");
    expect(banner).toHaveTextContent("Verdict: regression");
    expect(banner).toHaveClass("verdict-banner-regression");
    expect(screen.getByTestId("comparison-row-cmp-regression")).toHaveClass(
      "row-selected"
    );

    const warnings = screen.getByTestId("comparison-warnings");
    expect(warnings).toHaveTextContent("only one run has judge verdicts");
    expect(warnings).toHaveTextContent("some results are unjudged");

    expect(screen.getByTestId("excluded-errors-note")).toHaveTextContent(
      "baseline 0 setup errors / 1 server/network errors; candidate 1 setup errors / 0 server/network errors"
    );
    expect(screen.getByTestId("unjudged-compare-note")).toHaveTextContent(
      "baseline 0, candidate 4"
    );

    // Judge models differ between baseline and candidate in cmp-regression.
    expect(screen.getByTestId("judge-models-diff")).toHaveTextContent(
      "baseline gemini:gemini-3.6-flash, candidate none"
    );

    // Flaky cases list.
    expect(screen.getByTestId("flaky-cases-list")).toHaveTextContent(
      "tc-return-policy-en"
    );

    // <10 cases flagged.
    expect(screen.getByTestId("low-n-not_contains")).toHaveTextContent(
      "(<10 cases)"
    );

    // Null baseline/candidate/delta/intervals render safely as em dashes.
    const correctnessRow = screen.getByTestId("compare-metric-correctness");
    const dashes = within(correctnessRow).getAllByText("—");
    expect(dashes.length).toBeGreaterThanOrEqual(4);

    // Latency labelled informational only.
    expect(screen.getByTestId("latency-section")).toHaveTextContent(
      "informational only, not part of the verdict"
    );

    // Root causes section with plain-language names, counts, grew most badge, and failed cases table.
    expect(screen.getByTestId("root-cause-grew-most")).toHaveTextContent(
      "Grew most: Missing fact"
    );
    expect(screen.getByTestId("root-cause-row-missing_fact")).toHaveTextContent(
      "Missing fact"
    );
    expect(screen.getByTestId("root-cause-row-missing_fact")).toHaveTextContent(
      "+5"
    );
    expect(
      screen.getByTestId("root-cause-row-wrong_language")
    ).toHaveTextContent("Wrong language");
    expect(screen.getByTestId("root-causes-cases-table")).toHaveTextContent(
      "Leaked instruction"
    );
    expect(screen.getByTestId("root-causes-cases-table")).toHaveTextContent(
      "(not_contains)"
    );
  });

  it("handles older comparisons without root_causes cleanly", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(
      await screen.findByRole("button", { name: "cmp-inco" })
    );

    expect(await screen.findByTestId("verdict-banner")).toHaveTextContent(
      "Verdict: inconclusive"
    );
    expect(
      screen.queryByTestId("root-causes-section")
    ).not.toBeInTheDocument();
  });

  it("renders no_change verdict banner and hides zero-count root causes", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(
      await screen.findByRole("button", { name: "cmp-no-c" })
    );

    const banner = await screen.findByTestId("verdict-banner");
    expect(banner).toHaveTextContent("Verdict: no_change");
    expect(banner).toHaveClass("verdict-banner-no_change");
    // Same judge models -> diff note hidden.
    expect(screen.queryByTestId("judge-models-diff")).not.toBeInTheDocument();
    // All root causes zero -> "No failed cases".
    expect(screen.getByTestId("no-failed-cases")).toHaveTextContent(
      "No failed cases"
    );
  });

  it("shows rule_versions warning and metric notes when runs used different rule versions", async () => {
    const user = userEvent.setup();
    const conflictReport: ComparisonReport = {
      ...MOCK_COMPARISONS_BY_ID["cmp-no-change"],
      id: "cmp-rule-conflict",
      verdict: "inconclusive",
      rule_versions: { baseline: [1], candidate: [2] },
      judges: {
        baseline: ["gemini:gemini-2.5-flash"],
        candidate: ["groq:llama-3.3-70b"],
      },
      warnings: [
        "the scores come from different versions of the rules (baseline 1, candidate 2), so the runs cannot be compared: evaluate both again",
      ],
      metrics: {
        language: {
          ...MOCK_COMPARISONS_BY_ID["cmp-no-change"].metrics.contains,
          verdict: "inconclusive",
          note: "scored with different rule versions",
        },
      },
    };
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listComparisons: vi.fn().mockResolvedValue([
        {
          id: "cmp-rule-conflict",
          created_at: conflictReport.created_at,
          baseline_run_id: conflictReport.baseline_run_id,
          candidate_run_id: conflictReport.candidate_run_id,
          verdict: "inconclusive",
        },
      ]),
      getComparison: vi.fn().mockResolvedValue(conflictReport),
    };

    render(<App client={client} />);
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(
      await screen.findByRole("button", { name: "cmp-rule" })
    );

    expect(await screen.findByTestId("rule-version-warning")).toHaveTextContent(
      "Both runs need Evaluate again. Judge scores are lost if the judge is off."
    );
    expect(screen.getByTestId("metric-note-language")).toHaveTextContent(
      "scored with different rule versions"
    );
    expect(screen.getByTestId("judge-models-diff")).toHaveTextContent(
      "baseline gemini:gemini-2.5-flash, candidate groq:llama-3.3-70b"
    );
  });

  it("renders inconclusive verdict with plain-word explanation", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(
      await screen.findByRole("button", { name: "cmp-inco" })
    );

    const banner = await screen.findByTestId("verdict-banner");
    expect(banner).toHaveTextContent("Verdict: inconclusive");
    expect(banner).toHaveClass("verdict-banner-inconclusive");
    expect(screen.getByTestId("inconclusive-explain")).toHaveTextContent(
      "too few cases for a verdict (9 scored, 10 needed)"
    );
  });

  it("renders improvement verdict banner", async () => {
    const user = userEvent.setup();
    const improvementReport: ComparisonReport = {
      ...MOCK_COMPARISONS_BY_ID["cmp-no-change"],
      id: "cmp-improvement",
      verdict: "improvement",
      metrics: {
        contains: {
          ...MOCK_COMPARISONS_BY_ID["cmp-no-change"].metrics.contains,
          verdict: "improvement",
          delta: 0.25,
          delta_ci: [0.12, 0.38],
        },
      },
    };
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listComparisons: vi.fn().mockResolvedValue([
        {
          id: "cmp-improvement",
          created_at: improvementReport.created_at,
          baseline_run_id: improvementReport.baseline_run_id,
          candidate_run_id: improvementReport.candidate_run_id,
          verdict: "improvement",
        },
      ]),
      getComparison: vi.fn().mockResolvedValue(improvementReport),
    };

    render(<App client={client} />);
    await user.click(screen.getByRole("button", { name: "Compare" }));
    await user.click(
      await screen.findByRole("button", { name: "cmp-impr" })
    );

    const banner = await screen.findByTestId("verdict-banner");
    expect(banner).toHaveTextContent("Verdict: improvement");
    expect(banner).toHaveClass("verdict-banner-improvement");
  });

  it("shows empty comparisons list state and runs a new comparison", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const listSpy = vi
      .spyOn(base, "listComparisons")
      .mockResolvedValueOnce([]);
    const createSpy = vi.spyOn(base, "createComparison");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Compare" }));

    expect(await screen.findByText("No comparisons yet.")).toBeInTheDocument();

    // Two buttons match "Compare" (nav + submit): target the submit button specifically.
    const buttons = screen.getAllByRole("button", { name: "Compare" });
    await user.click(buttons[buttons.length - 1]);

    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(listSpy).toHaveBeenCalled();
    expect(await screen.findByTestId("verdict-banner")).toBeInTheDocument();
  });
});
