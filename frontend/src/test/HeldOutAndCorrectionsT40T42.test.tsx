import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  AppListItem,
  FinalCheckDetail,
  FinalCheckOverview,
  Run,
  RunResult,
  RunSummary,
  ScoreRow,
  SuiteListItem,
} from "../api";
import { CasesPage, formatSuiteLabel } from "../components/CasesPage";
import {
  FINAL_CHECK_POLL_MS,
  FinalCheckPanel,
} from "../components/FinalCheckPanel";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { RunDetailPage } from "../components/RunDetailPage";

const SAMPLE_APPS: AppListItem[] = [
  { id: "app-1", name: "Acme Bot", created_at: "2026-12-27T09:00:00Z" },
];

const SAMPLE_RUN: Run = {
  id: "run-t42-1",
  status: "completed",
  app_version_id: "ver-1",
  suite_id: "suite-1",
  app_name: "Acme Bot",
  version_label: "v1",
  suite_name: "Main suite",
  model: null,
  created_at: "2026-12-27T09:00:00Z",
  counts: { results: 1, errors: 0 },
};

const SAMPLE_RESULTS: RunResult[] = [
  {
    id: "res-1",
    test_case_id: "tc-1",
    repeat_index: 0,
    response: { text: "Refunds take 30 days.", debug: {} },
    latency_ms: 120,
    error: null,
  },
];

const SAMPLE_SCORES: ScoreRow[] = [
  {
    result_id: "res-1",
    metric: "correctness",
    value: 0,
    passed: false,
    judge: "gemini:gemini-3.6-flash",
    rationale: "Judge thought 30 days was wrong.",
  },
  {
    result_id: "res-1",
    metric: "contains",
    value: 1,
    passed: true,
    judge: "rule",
    rationale: "Matched required text.",
  },
];

const SAMPLE_SUMMARY: RunSummary = {
  run_id: SAMPLE_RUN.id,
  evaluated: true,
  metrics: {
    correctness: { passed: 0, failed: 1, pass_rate: 0 },
    contains: { passed: 1, failed: 0, pass_rate: 1 },
  },
  overall: { passed: 0, failed: 1, pass_rate: 0 },
  excluded: { config_error: 0, infra_error: 0 },
  unjudged: 0,
};

describe("T40 held-out questions & T42 judge corrections", () => {
  it("adds held_out checkbox with wording caveat on GenerateSuitePage", async () => {
    const user = userEvent.setup();
    const generateSuite = vi
      .fn()
      .mockResolvedValue({ suite_id: "suite-h1", status: "running" });

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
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
        messages: 20,
        daily_limit: 500,
        sent_today: 0,
        left_today: 500,
        fits_today: true,
        minutes_at_least: null,
      }),
      generateSuite,
      getSuiteGeneration: vi.fn().mockResolvedValue({
        suite_id: "suite-h1",
        status: "done",
        counts: {},
        warnings: [],
        suspect_count: 0,
        review: "",
      }),
    } as unknown as ApiClient;

    render(<GenerateSuitePage client={client} operator={true} />);
    await waitFor(() => {
      expect(screen.getByLabelText("Seed file text")).toBeInTheDocument();
    });

    const checkbox = screen.getByLabelText(
      "Keep some questions for a final check"
    );
    expect(checkbox).not.toBeChecked();
    await user.click(checkbox);
    expect(checkbox).toBeChecked();
    expect(screen.getByTestId("held-out-note")).toHaveTextContent(
      /topics themselves stay visible/i
    );

    await user.type(
      screen.getByLabelText("Seed file text"),
      "Q: Refund?\nA: 30 days."
    );
    await user.click(screen.getByRole("button", { name: /Generate suite/i }));
    await waitFor(() => {
      expect(generateSuite).toHaveBeenCalledWith(
        "app-1",
        expect.objectContaining({ held_out: true })
      );
    });
  });

  it("shows held-out wording explanation, 'too few to judge' as non-failure, and final check counts on CasesPage", async () => {
    const user = userEvent.setup();
    const suite: SuiteListItem = {
      id: "suite-ho",
      name: "Held-out suite",
      created_at: "2026-12-27T09:00:00Z",
      cases: { included: 120, excluded: 0, held_out: 36 },
      generation_status: "done",
    };
    expect(formatSuiteLabel(suite)).toContain("36 held out");

    const overview: FinalCheckOverview = {
      held_out: 36,
      topics: 12,
      held_out_by: "wording",
      can_judge: false,
      checks: [
        {
          id: "chk-base-1",
          app_version_id: "ver-1",
          created_at: "2026-12-27T09:00:00Z",
          status: "done",
          baseline_check_id: null,
        },
      ],
    };

    const runFinalCheck = vi.fn().mockResolvedValue({
      id: null,
      status: "not started",
      verdict: "too few to judge",
      held_out: 18,
      topics: 6,
      held_out_by: "wording",
      can_judge: false,
      note: "Fewer than 30 held-out questions.",
      counts: null,
    } satisfies FinalCheckDetail);

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([suite]),
      listAppVersions: vi
        .fn()
        .mockResolvedValue([{ id: "ver-1", label: "v1", notes: "" }]),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 0,
        limit: 20,
        offset: 0,
        cases: [],
      }),
      listFinalChecks: vi.fn().mockResolvedValue(overview),
      runFinalCheck,
      getFinalCheck: vi.fn(),
    } as unknown as ApiClient;

    render(<CasesPage client={client} />);
    const panel = await screen.findByTestId("final-check-panel");
    expect(panel).toHaveTextContent("36 held-out questions");
    expect(panel).toHaveTextContent("hidden wordings of visible topics");
    expect(panel).toHaveTextContent(
      /The topics themselves stay visible in other wordings/i
    );

    await user.selectOptions(
      screen.getByLabelText("Baseline check"),
      "chk-base-1"
    );
    await user.click(screen.getByRole("button", { name: "Run final check" }));

    const verdict = await screen.findByTestId("final-check-verdict");
    expect(verdict).toHaveTextContent("too few to judge");
    expect(verdict).not.toHaveClass("badge-failed");
    expect(screen.getByTestId("too-few-note")).toHaveTextContent(
      /not a failure/i
    );
    expect(runFinalCheck).toHaveBeenCalledWith("suite-ho", {
      app_version_id: "ver-1",
      baseline_check_id: "chk-base-1",
      repeats: 3,
    });
  });

  it("hides 'This verdict is wrong' when corrections are unavailable", async () => {
    const user = userEvent.setup();
    const client = {
      getRun: vi.fn().mockResolvedValue(SAMPLE_RUN),
      getRunResults: vi.fn().mockResolvedValue(SAMPLE_RESULTS),
      getRunScores: vi.fn().mockResolvedValue(SAMPLE_SCORES),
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
    } as unknown as ApiClient;

    render(
      <RunDetailPage client={client} runId={SAMPLE_RUN.id} onBack={() => {}} />
    );
    const expandBtn = await screen.findByRole("button", { name: /Details/i });
    await user.click(expandBtn);

    expect(
      screen.queryByRole("button", { name: "This verdict is wrong" })
    ).not.toBeInTheDocument();
  });

  it("lets owner type correction reason character by character, save mark, and take it back", async () => {
    const user = userEvent.setup();
    const createRunCorrection = vi.fn().mockResolvedValue({
      result_id: "res-1",
      metric: "correctness",
      passed: true,
      reason: "30 days matches policy",
      created_at: "2026-12-27T10:00:00Z",
      judge: { model: "gemini:gemini-3.6-flash", passed: false, rationale: "" },
      judge_now: {
        model: "gemini:gemini-3.6-flash",
        passed: false,
        rationale: "",
      },
    });
    const deleteRunCorrection = vi.fn().mockResolvedValue({ ok: true });

    const client = {
      getRun: vi.fn().mockResolvedValue(SAMPLE_RUN),
      getRunResults: vi.fn().mockResolvedValue(SAMPLE_RESULTS),
      getRunScores: vi.fn().mockResolvedValue(SAMPLE_SCORES),
      getRunSummary: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 0,
        limit: 50,
        offset: 0,
        cases: [],
      }),
      listRunCorrections: vi
        .fn()
        .mockResolvedValue({ available: true, corrections: [] }),
      createRunCorrection,
      deleteRunCorrection,
    } as unknown as ApiClient;

    render(
      <RunDetailPage client={client} runId={SAMPLE_RUN.id} onBack={() => {}} />
    );
    const expandBtn = await screen.findByRole("button", { name: /Details/i });
    await user.click(expandBtn);

    // Only judge verdict gets the button (not rule check `contains`)
    const wrongBtns = screen.getAllByRole("button", {
      name: "This verdict is wrong",
    });
    expect(wrongBtns).toHaveLength(1);
    await user.click(wrongBtns[0]);

    const reasonInput = screen.getByLabelText("Correction reason");
    await user.type(reasonInput, "30 days matches policy");
    expect(reasonInput).toHaveFocus();
    expect(reasonInput).toHaveValue("30 days matches policy");

    await user.click(screen.getByRole("button", { name: "Save mark" }));
    await waitFor(() => {
      expect(createRunCorrection).toHaveBeenCalledWith(SAMPLE_RUN.id, {
        result_id: "res-1",
        metric: "correctness",
        reason: "30 days matches policy",
      });
    });

    expect(
      await screen.findByTestId("correction-badge-res-1-correctness")
    ).toHaveTextContent("Owner: pass — 30 days matches policy");

    await user.click(screen.getByRole("button", { name: "Take back mark" }));
    await waitFor(() => {
      expect(deleteRunCorrection).toHaveBeenCalledWith(SAMPLE_RUN.id, {
        result_id: "res-1",
        metric: "correctness",
      });
    });
    expect(
      screen.queryByTestId("correction-badge-res-1-correctness")
    ).not.toBeInTheDocument();
  });

  it("shows error when 'Take back mark' fails even though edit form is closed", async () => {
    const user = userEvent.setup();
    const markedScores: ScoreRow[] = [
      {
        ...SAMPLE_SCORES[0],
        correction: {
          passed: true,
          reason: "Already marked",
          created_at: "2026-12-27T10:00:00Z",
          judge_passed: false,
        },
      },
      SAMPLE_SCORES[1],
    ];
    const client = {
      getRun: vi.fn().mockResolvedValue(SAMPLE_RUN),
      getRunResults: vi.fn().mockResolvedValue(SAMPLE_RESULTS),
      getRunScores: vi.fn().mockResolvedValue(markedScores),
      getRunSummary: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 0,
        limit: 50,
        offset: 0,
        cases: [],
      }),
      listRunCorrections: vi
        .fn()
        .mockResolvedValue({ available: true, corrections: [] }),
      deleteRunCorrection: vi
        .fn()
        .mockRejectedValue(new Error("Database unavailable")),
    } as unknown as ApiClient;

    render(
      <RunDetailPage client={client} runId={SAMPLE_RUN.id} onBack={() => {}} />
    );
    await user.click(await screen.findByRole("button", { name: /Details/i }));
    await user.click(screen.getByRole("button", { name: "Take back mark" }));

    expect(
      await screen.findByTestId("correction-error-res-1-correctness")
    ).toHaveTextContent("Database unavailable");
  });

  it("polls running final check until done, refreshes list, and stops polling", async () => {
    vi.useFakeTimers();
    try {
      const listFinalChecks = vi
        .fn()
        .mockResolvedValueOnce({
          held_out: 36,
          topics: 12,
          held_out_by: "wording",
          can_judge: true,
          checks: [],
        })
        .mockResolvedValueOnce({
          held_out: 36,
          topics: 12,
          held_out_by: "wording",
          can_judge: true,
          checks: [
            {
              id: "chk-live-1",
              app_version_id: "ver-1",
              created_at: "2026-12-27T10:00:00Z",
              status: "running",
              baseline_check_id: null,
            },
          ],
        })
        .mockResolvedValue({
          held_out: 36,
          topics: 12,
          held_out_by: "wording",
          can_judge: true,
          checks: [
            {
              id: "chk-live-1",
              app_version_id: "ver-1",
              created_at: "2026-12-27T10:00:00Z",
              status: "done",
              baseline_check_id: null,
            },
          ],
        });

      const runFinalCheck = vi.fn().mockResolvedValue({
        id: "chk-live-1",
        status: "running",
        verdict: null,
        counts: null,
      });

      const getFinalCheck = vi
        .fn()
        .mockResolvedValueOnce({
          id: "chk-live-1",
          status: "running",
          verdict: null,
          counts: null,
        })
        .mockResolvedValueOnce({
          id: "chk-live-1",
          status: "done",
          verdict: "pass",
          note: "All good.",
          counts: {
            candidate: {
              attempts: 36,
              passed: 35,
              failed: 1,
              not_scored: 0,
              metrics: {},
            },
          },
        });

      const client = {
        listFinalChecks,
        listAppVersions: vi
          .fn()
          .mockResolvedValue([{ id: "ver-1", label: "v1", notes: "" }]),
        runFinalCheck,
        getFinalCheck,
      } as unknown as ApiClient;

      render(
        <FinalCheckPanel
          client={client}
          appId="app-1"
          suiteId="suite-ho"
          heldOutHint={36}
        />
      );
      await act(async () => {
        await Promise.resolve();
      });

      const runBtn = screen.getByRole("button", { name: "Run final check" });
      await act(async () => {
        runBtn.click();
        await Promise.resolve();
      });

      expect(screen.getByTestId("final-check-result")).toHaveTextContent(
        "Status: running"
      );

      // First poll: still running
      await act(async () => {
        vi.advanceTimersByTime(FINAL_CHECK_POLL_MS);
        await Promise.resolve();
      });
      expect(getFinalCheck).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("final-check-result")).toHaveTextContent(
        "Status: running"
      );

      // Second poll: transitions to done and refreshes overview
      await act(async () => {
        vi.advanceTimersByTime(FINAL_CHECK_POLL_MS);
        await Promise.resolve();
      });
      expect(getFinalCheck).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("final-check-result")).toHaveTextContent(
        "Status: done"
      );
      expect(screen.getByTestId("final-check-verdict")).toHaveTextContent(
        "pass"
      );
      expect(listFinalChecks.mock.calls.length).toBeGreaterThanOrEqual(3);

      // Advancing further must not keep polling
      await act(async () => {
        vi.advanceTimersByTime(FINAL_CHECK_POLL_MS * 3);
        await Promise.resolve();
      });
      expect(getFinalCheck).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops polling and shows error after repeated poll failures", async () => {
    vi.useFakeTimers();
    try {
      const getFinalCheck = vi
        .fn()
        .mockRejectedValue(new Error("Network down"));
      const client = {
        listFinalChecks: vi.fn().mockResolvedValue({
          held_out: 36,
          topics: 12,
          held_out_by: "topic",
          can_judge: true,
          checks: [
            {
              id: "chk-past-run",
              app_version_id: "ver-1",
              created_at: "2026-12-27T10:00:00Z",
              status: "running",
              baseline_check_id: null,
            },
          ],
        }),
        listAppVersions: vi
          .fn()
          .mockResolvedValue([{ id: "ver-1", label: "v1", notes: "" }]),
        runFinalCheck: vi.fn().mockResolvedValue({
          id: "chk-fail-1",
          status: "running",
          verdict: null,
        }),
        getFinalCheck,
      } as unknown as ApiClient;

      render(
        <FinalCheckPanel
          client={client}
          appId="app-1"
          suiteId="suite-ho"
          heldOutHint={36}
        />
      );
      await act(async () => {
        await Promise.resolve();
      });

      await act(async () => {
        screen.getByRole("button", { name: "Run final check" }).click();
        await Promise.resolve();
      });

      for (let i = 0; i < 3; i += 1) {
        await act(async () => {
          vi.advanceTimersByTime(FINAL_CHECK_POLL_MS);
          await Promise.resolve();
        });
      }

      expect(getFinalCheck).toHaveBeenCalledTimes(3);
      expect(screen.getByTestId("final-check-error")).toHaveTextContent(
        /Polling stopped after 3 failed attempts/i
      );
    } finally {
      vi.useRealTimers();
    }
  });
});
