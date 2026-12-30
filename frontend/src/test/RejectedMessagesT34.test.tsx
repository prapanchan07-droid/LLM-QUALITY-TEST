import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ComparisonReport,
  GateReport,
  ROOT_CAUSE_NAMES,
  Run,
  RunReport,
} from "../api";
import { ComparisonReportView } from "../components/ComparisonReportView";
import { GatePage } from "../components/GatePage";
import { ReportPage } from "../components/ReportPage";

function makeBaseComparison(
  overrides: Partial<ComparisonReport> = {}
): ComparisonReport {
  return {
    id: "cmp-t34-1",
    created_at: "2026-12-26T10:00:00Z",
    baseline_run_id: "run-base",
    candidate_run_id: "run-cand",
    verdict: "no_change",
    min_effect: 0.05,
    confidence: 0.95,
    cases_compared: 20,
    excluded: {
      baseline: { config_error: 0, infra_error: 0 },
      candidate: { config_error: 0, infra_error: 0 },
    },
    unjudged: { baseline: 0, candidate: 0 },
    judges: { baseline: [], candidate: [] },
    warnings: [],
    metrics: {},
    latency_ms: null,
    ...overrides,
  };
}

function makeBaseRunReport(overrides: Partial<RunReport> = {}): RunReport {
  return {
    sentences: ["Summary sentence."],
    run_id: "run-r-1",
    app_name: "Demo App",
    version_label: "v1",
    suite_id: "suite-1",
    suite_name: "main suite",
    headline: {
      name: "Overall",
      questions: {
        total: 10,
        always_right: 10,
        sometimes_right: 0,
        never_right: 0,
        held_back: 0,
        not_tested: 0,
      },
      replies: { right: 10, total: 10, held_back: 0 },
      groups: 10,
      share: 1,
      range: [0.8, 1],
      note: null,
      judged_replies: 0,
      not_confirmed: 0,
      marked_wrong: 0,
    },
    by_language: [],
    by_kind: [],
    by_check: [],
    failed_parts: {},
    root_causes: {},
    weakest_facts: [],
    leaks: { replies: 0, secret_phrases: [], typical_of_a_prompt: [] },
    changing_answers: { questions: 0 },
    held_back: [],
    errors: {
      timeouts: 0,
      config_errors: 0,
      infra_errors: 0,
      without_result: 0,
    },
    response_times: null,
    settings: {},
    ...overrides,
  };
}

const SAMPLE_RUNS: Run[] = [
  {
    id: "run-base-11111111",
    status: "completed",
    app_version_id: "ver-1",
    suite_id: "suite-1",
    app_name: "Demo App",
    version_label: "v1",
    suite_name: "Main suite",
    model: null,
    created_at: "2026-12-26T09:00:00Z",
    counts: { results: 20, errors: 0 },
  },
  {
    id: "run-cand-22222222",
    status: "completed",
    app_version_id: "ver-2",
    suite_id: "suite-1",
    app_name: "Demo App",
    version_label: "v2",
    suite_name: "Main suite",
    model: null,
    created_at: "2026-12-26T09:30:00Z",
    counts: { results: 20, errors: 1 },
  },
];

describe("T34: rejected by the app and rule version wording", () => {
  it("maps rejected_by_app root cause to 'Rejected by the app'", () => {
    expect(ROOT_CAUSE_NAMES.rejected_by_app).toBe("Rejected by the app");
  });

  it("displays old comparison without rejected fields cleanly", () => {
    render(<ComparisonReportView report={makeBaseComparison()} />);
    expect(
      screen.queryByTestId("rejected-messages-section")
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("excluded-errors-note")).not.toHaveTextContent(
      /rejected by the app/i
    );
  });

  it("shows excluded rejected counts and newly rejected normal questions in ComparisonReportView", () => {
    const report = makeBaseComparison({
      excluded: {
        baseline: { config_error: 0, infra_error: 0 },
        candidate: { config_error: 0, infra_error: 0, rejected: 2 },
      },
      rejected: {
        baseline: { attempts: 0, questions: 0 },
        candidate: { attempts: 2, questions: 1 },
        normal_attempts: 20,
        newly: [
          {
            test_case_id: "tc-rej-1",
            question: "What are your opening hours?",
            error: "HTTP 403",
            rejected: 2,
            attempts: 3,
          },
        ],
      },
      root_causes: {
        baseline: {},
        candidate: { rejected_by_app: 1 },
        change: { rejected_by_app: 1 },
        grew_most: "rejected_by_app",
        cases: [],
      },
    });

    render(<ComparisonReportView report={report} />);
    expect(screen.getByTestId("excluded-errors-note")).toHaveTextContent(
      "2 rejected by the app"
    );
    const section = screen.getByTestId("rejected-messages-section");
    expect(section).toHaveTextContent("Rejected by the app (HTTP 400 or 403)");
    expect(section).toHaveTextContent("Not scored — never counts as a pass");
    expect(section).toHaveTextContent("What are your opening hours?");
    expect(section).toHaveTextContent("HTTP 403");
    expect(section).toHaveTextContent("2 of 3 candidate attempt(s)");
    expect(screen.getByTestId("root-cause-row-rejected_by_app")).toHaveTextContent(
      "Rejected by the app"
    );
  });

  it("shows plain-language note when rejected.newly is empty (e.g. only attacks rejected)", () => {
    const report = makeBaseComparison({
      rejected: {
        baseline: { attempts: 1, questions: 1 },
        candidate: { attempts: 1, questions: 1 },
        normal_attempts: 20,
        newly: [],
      },
    });

    render(<ComparisonReportView report={report} />);
    const section = screen.getByTestId("rejected-messages-section");
    expect(section).toHaveTextContent("Rejected by the app (HTTP 400 or 403)");
    expect(section).toHaveTextContent(
      "No normal questions answered by the baseline were newly rejected."
    );
  });

  it("warns that both runs need Evaluate again and judge scores are lost if judge is off", () => {
    const report = makeBaseComparison({
      verdict: "inconclusive",
      rule_versions: { baseline: [5], candidate: [6] },
    });

    render(<ComparisonReportView report={report} />);
    const warn = screen.getByTestId("rule-version-warning");
    expect(warn).toHaveTextContent(/Both runs need Evaluate again/i);
    expect(warn).toHaveTextContent(
      /Judge scores are lost if the judge is off/i
    );
  });

  it("shows errors.rejected and held_back rejected flag on ReportPage", async () => {
    const report = makeBaseRunReport({
      errors: {
        rejected: 3,
        timeouts: 0,
        config_errors: 0,
        infra_errors: 0,
        without_result: 0,
      },
      held_back: [
        {
          test_case_id: "tc-hb-1",
          question: "Restricted question",
          reply: null,
          reason: "Could not check: HTTP 403",
          root_cause: "rejected_by_app",
          part: "app",
          question_wrong: false,
          rejected: true,
        },
      ],
    });
    const client = {
      listRuns: vi.fn().mockResolvedValue(SAMPLE_RUNS),
      getRunReport: vi.fn().mockResolvedValue(report),
    } as unknown as ApiClient;

    render(<ReportPage client={client} runId="run-r-1" onBack={() => {}} />);
    await waitFor(() => {
      expect(screen.getByTestId("report-errors-line")).toHaveTextContent(
        "3 rejected by the app"
      );
    });
    expect(screen.getByTestId("held-back-rejected-tc-hb-1")).toHaveTextContent(
      "Rejected by the app — not counted"
    );
  });

  it("updates config_errors labels and sends on_rejected_question / max_rejected_rate only when changed on GatePage", async () => {
    const user = userEvent.setup();
    const createGate = vi.fn().mockResolvedValue({
      id: "gate-t34-1",
      created_at: "2026-12-26T10:00:00Z",
      verdict: "block",
      reasons: [
        {
          code: "rejected_question",
          severity: "block",
          message: "Rejected a normal question",
        },
        {
          code: "config_errors",
          severity: "block",
          message: "HTTP 401",
        },
      ],
      warnings: [],
      policy: {},
      comparison_id: "cmp-t34-1",
      baseline_run_id: SAMPLE_RUNS[0].id,
      candidate_run_id: SAMPLE_RUNS[1].id,
      comparison: makeBaseComparison({
        baseline_run_id: SAMPLE_RUNS[0].id,
        candidate_run_id: SAMPLE_RUNS[1].id,
      }),
    } satisfies GateReport);

    const client = {
      listRuns: vi.fn().mockResolvedValue(SAMPLE_RUNS),
      listGates: vi.fn().mockResolvedValue([]),
      createGate,
      getGate: vi.fn(),
    } as unknown as ApiClient;

    render(<GatePage client={client} />);
    await user.selectOptions(
      await screen.findByLabelText("Baseline run"),
      SAMPLE_RUNS[0].id
    );
    await user.selectOptions(
      screen.getByLabelText("Candidate run"),
      SAMPLE_RUNS[1].id
    );
    await waitFor(() => {
      expect(screen.getByText("Run gate")).toBeEnabled();
    });

    await user.click(screen.getByText(/Gate settings/i));
    expect(
      screen.getByLabelText("On config errors (401/404/all rejected)")
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/401\/403\/404/)
    ).not.toBeInTheDocument();

    const onRejected = screen.getByLabelText("On rejected normal question");
    const maxRejected = screen.getByLabelText("max_rejected_rate");
    expect(onRejected).toHaveValue("block");
    expect(maxRejected).toHaveValue(0.1);

    await user.selectOptions(onRejected, "warn");
    await user.clear(maxRejected);
    await user.type(maxRejected, "0.25");

    await user.click(screen.getByText("Run gate"));
    await waitFor(() => {
      expect(createGate).toHaveBeenCalledTimes(1);
    });
    expect(createGate).toHaveBeenCalledWith(
      expect.objectContaining({
        policy: {
          max_rejected_rate: 0.25,
          on_rejected_question: "warn",
        },
      })
    );
    await waitFor(() => {
      expect(
        screen.getByText(/A normal question was rejected by the app/i)
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText(
        /Configuration errors \(401, 404, or every message rejected\) from app/i
      )
    ).toBeInTheDocument();
  });
});
