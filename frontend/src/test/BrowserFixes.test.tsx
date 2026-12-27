import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, ComparisonReport, Run, createMockApiClient } from "../api";
import { MOCK_COMPARISONS_BY_ID } from "../mocks/data";

describe("T12e browser-check fixes", () => {
  it("shows names with 8-char IDs and filters candidates to the same suite without preselecting mismatched suites", async () => {
    const user = userEvent.setup();
    const runs: Run[] = [
      {
        id: "11111111-aaaa-bbbb-cccc-000000000001",
        status: "completed",
        app_version_id: "vvvvvvvv-0001-0001-0001-000000000001",
        suite_id: "ssssssss-0001-0001-0001-000000000001",
        app_name: "Acme Store",
        version_label: "v1-baseline",
        suite_name: "Smoke 38",
        model: "gemini-2.5-flash",
        created_at: "2026-12-24T10:00:00Z",
        counts: { results: 38, errors: 0 },
      },
      {
        id: "22222222-aaaa-bbbb-cccc-000000000002",
        status: "completed",
        app_version_id: "vvvvvvvv-0002-0002-0002-000000000002",
        suite_id: "ssssssss-0002-0002-0002-000000000002",
        app_name: "Vaigai Mobile",
        version_label: "v1",
        suite_name: "Multilingual 15",
        model: "gemini-2.5-flash",
        created_at: "2026-12-24T10:05:00Z",
        counts: { results: 15, errors: 0 },
      },
      {
        id: "33333333-aaaa-bbbb-cccc-000000000003",
        status: "completed",
        app_version_id: "vvvvvvvv-0003-0003-0003-000000000003",
        suite_id: "ssssssss-0001-0001-0001-000000000001",
        app_name: "Acme Store",
        version_label: "v2-hallucinate",
        suite_name: "Smoke 38",
        model: "gemini-2.5-flash",
        created_at: "2026-12-24T10:10:00Z",
        counts: { results: 38, errors: 0 },
      },
    ];

    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listRuns: vi.fn().mockResolvedValue(runs),
      listComparisons: vi.fn().mockResolvedValue([]),
    };

    render(<App client={client} />);
    await user.click(screen.getByRole("button", { name: "Compare" }));

    const baseSelect = await screen.findByLabelText("Baseline run");
    const candSelect = screen.getByLabelText("Candidate run");

    // API returns runs newest first: pool[0] (runs[0]) is candidate,
    // and the run before it on the same suite (runs[2]) is baseline.
    expect(baseSelect).toHaveValue(runs[2].id);
    expect(candSelect).toHaveValue(runs[0].id);

    const candOptions = within(candSelect).getAllByRole("option");
    expect(candOptions).toHaveLength(2);
    expect(candOptions.map((o) => o.textContent).join(" ")).toContain(
      "Acme Store • v2-hallucinate • Smoke 38 (33333333)"
    );
    expect(candOptions.map((o) => o.textContent).join(" ")).not.toContain(
      "Vaigai Mobile"
    );

    // Switching baseline to Vaigai Mobile restricts candidate dropdown to Vaigai suite.
    await user.selectOptions(baseSelect, runs[1].id);
    const updatedCandOptions = within(candSelect).getAllByRole("option");
    expect(updatedCandOptions).toHaveLength(1);
    expect(updatedCandOptions[0]).toHaveValue(runs[1].id);
  });

  it("paginates past comparisons to 10 with Show more and shows test questions (10 + Show all) in failed cases", async () => {
    const user = userEvent.setup();
    const manyComparisons = Array.from({ length: 12 }, (_, i) => ({
      id: `cmp-item-${String(i).padStart(2, "0")}-abcdef12`,
      created_at: "2026-12-24T10:00:00Z",
      baseline_run_id: "base-run-12345678",
      candidate_run_id: "cand-run-87654321",
      verdict: "regression" as const,
      app_name: "Nimbus Cloud",
      suite_name: "RAG 206",
      baseline_label: "v1-ok",
      candidate_label: "v2-broken",
    }));

    const failedCases = Array.from({ length: 12 }, (_, i) => ({
      test_case_id: `case-${String(i).padStart(4, "0")}-99999999`,
      category: "grounded",
      baseline: null,
      candidate: { root_cause: "missing_fact", failed_checks: ["contains"] },
    }));

    const suiteCases = failedCases.map((c, i) => ({
      id: c.test_case_id,
      category: "grounded",
      group: null,
      input: { message: `What is Nimbus outage SLA #${i + 1}?` },
      expected: {},
      excluded: false,
      suspect_reason: null,
    }));

    const detail: ComparisonReport = {
      ...MOCK_COMPARISONS_BY_ID["cmp-regression"],
      id: manyComparisons[0].id,
      app_name: "Nimbus Cloud",
      suite_name: "RAG 206",
      suite_id: "suite-rag-206",
      judges: { baseline: [], candidate: [] },
      warnings: [
        "some results are unjudged: judge metrics cover only part of the runs",
      ],
      root_causes: {
        baseline: { missing_fact: 0 },
        candidate: { missing_fact: 12 },
        change: { missing_fact: 12 },
        grew_most: "missing_fact",
        cases: failedCases,
      },
    };

    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listComparisons: vi.fn().mockResolvedValue(manyComparisons),
      getComparison: vi.fn().mockResolvedValue(detail),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: suiteCases.length,
        limit: 200,
        offset: 0,
        cases: suiteCases,
      }),
    };

    render(<App client={client} />);
    await user.click(screen.getByRole("button", { name: "Compare" }));

    // Only 10 past items shown initially.
    const showMoreBtn = await screen.findByRole("button", {
      name: /Show more \(2 remaining\)/,
    });
    expect(screen.getAllByTestId(/^comparison-row-/)).toHaveLength(10);

    await user.click(showMoreBtn);
    expect(screen.getAllByTestId(/^comparison-row-/)).toHaveLength(12);

    // Open first comparison; report renders above the past list.
    await user.click(
      within(screen.getByTestId(`comparison-row-${manyComparisons[0].id}`)).getByRole(
        "button"
      )
    );

    const reportArea = await screen.findByTestId("comparison-report-area");
    expect(
      within(reportArea).getByTestId("unjudged-compare-note")
    ).toHaveTextContent("The LLM judge was not used.");
    expect(
      within(reportArea).getByTestId("comparison-warnings")
    ).toHaveTextContent("The LLM judge was not used.");
    expect(
      within(reportArea).getByTestId("comparison-warnings")
    ).not.toHaveTextContent("some results are unjudged");

    // Failed cases table shows questions and caps at 10 with Show all.
    expect(
      await within(reportArea).findByText("What is Nimbus outage SLA #1?")
    ).toBeInTheDocument();
    const table = within(reportArea).getByTestId("root-causes-cases-table");
    expect(within(table).getAllByRole("row")).toHaveLength(11); // header + 10 rows

    await user.click(
      within(reportArea).getByRole("button", { name: "Show all (12)" })
    );
    expect(within(table).getAllByRole("row")).toHaveLength(13); // header + 12 rows
  });

  it("preselects an app that has a finished suite with cases", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listApps: vi.fn().mockResolvedValue([
        {
          id: "app-empty",
          name: "Empty App",
          created_at: "2026-12-24T09:00:00Z",
        },
        {
          id: "app-ready",
          name: "Ready App",
          created_at: "2026-12-24T09:05:00Z",
        },
      ]),
      listAppSuites: vi.fn().mockImplementation(async (appId: string) => {
        if (appId === "app-empty") {
          return [
            {
              id: "suite-running",
              name: "Still generating",
              created_at: "2026-12-24T09:01:00Z",
              cases: { included: 0, excluded: 0 },
              generation_status: "running",
            },
          ];
        }
        return [
          {
            id: "suite-ready",
            name: "Ready 38",
            created_at: "2026-12-24T09:06:00Z",
            cases: { included: 38, excluded: 0 },
            generation_status: "done",
          },
        ];
      }),
    };

    render(<App client={client} />);
    await user.click(screen.getByRole("button", { name: "Cases" }));

    const appSelect = await screen.findByLabelText("App");
    await screen.findByRole("option", { name: "Ready App" });
    expect(appSelect).toHaveValue("app-ready");
  });
});
