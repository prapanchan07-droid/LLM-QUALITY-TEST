import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ApiError,
  AppConnectionSettings,
  AppListItem,
  ComparisonReport,
  Run,
  RunSummary,
} from "../api";
import { AppsPage } from "../components/AppsPage";
import { CasesPage } from "../components/CasesPage";
import { ComparisonReportView } from "../components/ComparisonReportView";
import { GatePage } from "../components/GatePage";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { RunDetailPage } from "../components/RunDetailPage";
import { RunsPage } from "../components/RunsPage";

const SAMPLE_APPS: AppListItem[] = [
  { id: "app-1", name: "Acme Bot", created_at: "2026-12-27T10:00:00Z" },
];

const SAMPLE_RUN: Run = {
  id: "run-t44-1",
  status: "completed",
  app_version_id: "ver-1",
  suite_id: "suite-1",
  app_name: "Acme Bot",
  version_label: "v1",
  suite_name: "Main suite",
  model: null,
  created_at: "2026-12-27T10:00:00Z",
  counts: { results: 5, errors: 0 },
};

const SAMPLE_SUMMARY: RunSummary = {
  run_id: SAMPLE_RUN.id,
  evaluated: true,
  metrics: {},
  overall: { passed: 5, failed: 0, pass_rate: 1 },
  excluded: { config_error: 0, infra_error: 0 },
  unjudged: 0,
};

const BASE_CONN: AppConnectionSettings = {
  body: null,
  request: { message: "message", language: "language" },
  response: { reply: "reply", debug: "debug" },
  key_header: "Authorization",
  key_prefix: "Bearer",
  headers: {},
  max_parallel: 4,
  requests_per_minute: null,
  timeout_s: 30,
  key_is_set: true,
  daily_limit: 500,
  sent_today: 0,
  left_today: 500,
  stream_path: null,
  stream_end: "marker",
};

describe("T44–T49 dashboard features", () => {
  it("T44: lets operator pick Claude judge with explicit consent and shows 409/422 verbatim", async () => {
    const user = userEvent.setup();
    const evaluateRun = vi
      .fn()
      .mockRejectedValueOnce(new ApiError("QE_ANTHROPIC_KEY is not set", 409))
      .mockResolvedValueOnce({ id: SAMPLE_RUN.id, judge: true });

    const client = {
      getRun: vi.fn().mockResolvedValue(SAMPLE_RUN),
      getRunResults: vi.fn().mockResolvedValue([]),
      getRunScores: vi.fn().mockResolvedValue([]),
      getRunSummary: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 0,
        limit: 50,
        offset: 0,
        cases: [],
      }),
      listRunCorrections: vi
        .fn()
        .mockResolvedValue({ available: false, corrections: [] }),
      evaluateRun,
    } as unknown as ApiClient;

    render(
      <RunDetailPage
        client={client}
        runId={SAMPLE_RUN.id}
        operator={true}
        onBack={() => {}}
      />
    );
    await waitFor(() => {
      expect(screen.getByText("Evaluate")).toBeInTheDocument();
    });

    await user.click(screen.getByLabelText("Use LLM judge"));
    const providerSelect = screen.getByLabelText("Judge provider");
    expect(providerSelect).toHaveValue("gemini");

    await user.selectOptions(providerSelect, "claude");
    const consentLabel = screen.getByTestId("claude-consent-label");
    expect(consentLabel).toHaveTextContent(
      "My replies are synthetic or public and may be sent to Claude (paid, Anthropic). With the default model, Claude Haiku 5.5, a drop in faithfulness can block a release; correctness is reported only."
    );

    const evalBtn = screen.getByRole("button", { name: "Evaluate" });
    expect(evalBtn).toBeDisabled();

    await user.click(consentLabel.querySelector("input")!);
    expect(evalBtn).toBeEnabled();

    await user.click(evalBtn);
    expect(
      await screen.findByText(/QE_ANTHROPIC_KEY is not set/i)
    ).toBeInTheDocument();
    expect(evaluateRun).toHaveBeenCalledWith(SAMPLE_RUN.id, {
      judge: true,
      allowExternalLlm: true,
      judgeBy: "claude",
      allowClaude: true,
    });
  });

  it("T44 & T45: marks uncalibrated judge metric as 'reported only' and highlights READ BEFORE YOU RELEASE warning", () => {
    const report: ComparisonReport = {
      id: "cmp-t44-1",
      created_at: "2026-12-27T10:00:00Z",
      baseline_run_id: "run-1",
      candidate_run_id: "run-2",
      verdict: "no_change",
      min_effect: 0.05,
      confidence: 0.95,
      cases_compared: 30,
      excluded: {
        baseline: { config_error: 0, infra_error: 0 },
        candidate: { config_error: 0, infra_error: 0 },
      },
      unjudged: { baseline: 0, candidate: 0 },
      judges: { baseline: ["claude:opus"], candidate: ["claude:opus"] },
      warnings: [
        "READ BEFORE YOU RELEASE: correctness dropped on 4 questions.",
      ],
      metrics: {
        correctness: {
          verdict: "regression",
          cases_scored: 30,
          attempts: { baseline: 30, candidate: 30 },
          baseline: { passed: 28, total: 30, pass_rate: 0.93, ci: [0.8, 0.98] },
          candidate: { passed: 20, total: 30, pass_rate: 0.67, ci: [0.5, 0.8] },
          delta: -0.26,
          delta_ci: [-0.4, -0.1],
          z_interval: null,
          delta_including_flaky: -0.26,
          flaky_cases: [],
          note: null,
          calibrated: false,
          cases: [],
        },
      },
      latency_ms: null,
    };

    render(<ComparisonReportView report={report} />);
    expect(screen.getByTestId("reported-only-correctness")).toHaveTextContent(
      "reported only"
    );
    expect(screen.getByTestId("read-before-release-warning")).toHaveTextContent(
      /READ BEFORE YOU RELEASE/i
    );
  });

  it("T45 & T46: GatePage includes min_judged_groups (30), contacts, on_made_up_contact, and made_up_contact reason", async () => {
    const user = userEvent.setup();
    const client = {
      listRuns: vi.fn().mockResolvedValue([SAMPLE_RUN]),
      listGates: vi.fn().mockResolvedValue([]),
      createGate: vi.fn(),
      getGate: vi.fn(),
    } as unknown as ApiClient;

    render(<GatePage client={client} />);
    await waitFor(() => {
      expect(screen.getByText(/Gate settings/i)).toBeInTheDocument();
    });

    await user.click(screen.getByText(/Gate settings/i));
    expect(screen.getByLabelText("min_judged_groups")).toHaveValue(30);
    expect(screen.getByLabelText("On made-up contact")).toHaveValue("block");
    expect(screen.getByText("Made-up contacts")).toBeInTheDocument();
  });

  it("T47: uploads conversation pack with warning, shows history on CasesPage, and mentions {{history}} on AppsPage", async () => {
    const user = userEvent.setup();
    const createConversationSuite = vi.fn().mockResolvedValue({
      suite_id: "conv-1",
      cases: 2,
      warning: "Add {{history}} to your body template before running.",
    });

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([
        {
          id: "suite-conv",
          name: "Conv Suite",
          created_at: "2026-12-27T09:00:00Z",
          cases: { included: 1, excluded: 0 },
          generation_status: "done",
        },
      ]),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 1,
        limit: 20,
        offset: 0,
        cases: [
          {
            id: "c-conv-1",
            category: "grounded",
            group: "conv-1",
            input: {
              history: [
                { role: "user", content: "Do you deliver to Chennai?" },
                { role: "assistant", content: "Yes, in 3 days." },
              ],
              message: "How much does it cost?",
            },
            expected: { must_contain: ["free"] },
            excluded: false,
            suspect_reason: null,
          },
        ],
      }),
      getAppProfile: vi.fn().mockResolvedValue({
        about: {
          purpose: "",
          users: "",
          languages: ["en"],
          allowed_topics: [],
          forbidden_topics: [],
          secret_phrases: [],
          refuse_style: "",
          tone: "",
          confirmed: false,
        },
        facts: [],
        draft: null,
        counts: { confirmed: 0, unconfirmed: 0, with_problem: 0 },
        suggested_secrets: [],
        secret_phrases_not_taken_over: 0,
      }),
      getEstimate: vi.fn().mockResolvedValue({
        messages: 10,
        daily_limit: 500,
        sent_today: 0,
        left_today: 500,
        fits_today: true,
        minutes_at_least: null,
      }),
      createConversationSuite,
    } as unknown as ApiClient;

    const { unmount } = render(
      <GenerateSuitePage client={client} operator={true} />
    );
    await waitFor(() => {
      expect(screen.getByLabelText("Conversation pack text")).toBeInTheDocument();
    });
    fireEvent.change(screen.getByLabelText("Conversation pack text"), {
      target: {
        value:
          '{"name":"Test","cases":[{"history":[{"role":"user","content":"Hi"}],"message":"Bye"}]}',
      },
    });
    await user.click(
      screen.getByRole("button", { name: "Create conversation suite" })
    );
    expect(
      await screen.findByTestId("conversation-suite-warning")
    ).toHaveTextContent(/Add \{\{history\}\}/);
    unmount();

    render(<CasesPage client={client} />);
    const historyBox = await screen.findByTestId("case-history-c-conv-1");
    expect(historyBox).toHaveTextContent("Do you deliver to Chennai?");
    expect(historyBox).toHaveTextContent("Yes, in 3 days.");
  });

  it("T48: supports stream_path, stream_end, bad_stream, streamed_reply suggestion, and {{history}} help on AppsPage", async () => {
    const user = userEvent.setup();
    const updateAppConnection = vi.fn().mockResolvedValue({
      ...BASE_CONN,
      stream_path: "choices.0.delta.content",
      stream_end: "close",
    });
    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      getAppConnection: vi.fn().mockResolvedValue(BASE_CONN),
      updateAppConnection,
      testAppConnection: vi
        .fn()
        .mockResolvedValueOnce({
          ok: false,
          problem: "streamed_reply",
          message: "Streamed reply detected.",
          http_status: 200,
          latency_ms: 80,
          reply: null,
          fields: [],
          answer: null,
        })
        .mockResolvedValueOnce({
          ok: false,
          problem: "bad_stream",
          message: "Stream ended unexpectedly.",
          http_status: 200,
          latency_ms: 90,
          reply: null,
          fields: [],
          answer: null,
        }),
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator={true} />);
    await user.click(
      await screen.findByRole("button", { name: "Connection settings" })
    );
    await waitFor(() => {
      expect(screen.getByLabelText("Stream path")).toBeInTheDocument();
    });
    expect(screen.getByText(/earlier conversation turns/i)).toBeInTheDocument();

    await user.type(
      screen.getByLabelText("Stream path"),
      "choices.0.delta.content"
    );
    await user.selectOptions(screen.getByLabelText("Stream end"), "close");
    await user.click(screen.getByRole("button", { name: "Save and test" }));

    expect(updateAppConnection).toHaveBeenCalledWith("app-1", {
      stream_path: "choices.0.delta.content",
      stream_end: "close",
    });
    expect(
      await screen.findByTestId("stream-path-suggestion")
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(await screen.findByText(/bad stream/i)).toBeInTheDocument();
  });

  it("T49: imports recorded answers, displays warnings, and marks imported runs", async () => {
    const user = userEvent.setup();
    const importedRun: Run = {
      ...SAMPLE_RUN,
      id: "run-imp-1",
      config: { imported: true },
    };
    const importRecording = vi.fn().mockResolvedValue({
      run_id: "run-imp-1",
      suite_id: "suite-imp-1",
      version_id: "ver-imp-1",
      results: 3,
      warnings: ["1 row skipped (empty reply)"],
    });

    const client = {
      listRuns: vi
        .fn()
        .mockResolvedValueOnce([SAMPLE_RUN])
        .mockResolvedValue([importedRun, SAMPLE_RUN]),
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppVersions: vi
        .fn()
        .mockResolvedValue([{ id: "ver-1", label: "v1", notes: "" }]),
      listAppSuites: vi.fn().mockResolvedValue([]),
      getEstimate: vi.fn(),
      importRecording,
    } as unknown as ApiClient;

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    await waitFor(() => {
      expect(screen.getByTestId("import-recording-panel")).toBeInTheDocument();
    });

    const fileInput = screen.getByLabelText("Recording file");
    const file = new File(["question,reply\nHi,Hello"], "log.csv", {
      type: "text/csv",
    });
    await user.upload(fileInput, file);
    await user.type(screen.getByLabelText("Import version label"), "july-log");
    await user.type(screen.getByLabelText("Import suite name"), "July log");
    await user.click(screen.getByRole("button", { name: "Import answers" }));

    expect(
      await screen.findByTestId("import-recording-warnings")
    ).toHaveTextContent("1 row skipped (empty reply)");
    expect(
      await screen.findByTestId("imported-badge-run-imp-1")
    ).toHaveTextContent("imported");
  });
});
