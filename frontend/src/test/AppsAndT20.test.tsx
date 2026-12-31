import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import {
  ApiClient,
  ApiError,
  ComparisonReport,
  GateReport,
  Run,
  createMockApiClient,
} from "../api";
import { MOCK_COMPARISONS_BY_ID, MOCK_GATES_BY_ID } from "../mocks/data";

describe("T20: Apps page, estimates, single failures, wording, and T17b", () => {
  it("validates _TEST_KEY, blocks MODEL placeholder, sends only changed fields, shows answer, and refreshes sent_today", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    const createAppSpy = vi.spyOn(base, "createApp");
    const updateSpy = vi.spyOn(base, "updateAppConnection");
    const getConnSpy = vi
      .spyOn(base, "getAppConnection")
      .mockResolvedValueOnce({
        body: null,
        request: { message: "message", language: "language" },
        response: { reply: "reply", debug: "custom_debug" },
        key_header: "Authorization",
        key_prefix: "Bearer",
        headers: {},
        max_parallel: 4,
        requests_per_minute: null,
        timeout_s: 30,
        key_is_set: true,
        daily_limit: 100,
        sent_today: 20,
        left_today: 80,
      })
      .mockResolvedValue({
        body: null,
        request: { message: "message", language: "language" },
        response: { reply: "output_text", debug: "custom_debug" },
        key_header: "Authorization",
        key_prefix: "Bearer",
        headers: {},
        max_parallel: 4,
        requests_per_minute: null,
        timeout_s: 30,
        key_is_set: true,
        daily_limit: 100,
        sent_today: 21,
        left_today: 79,
      });
    const testSpy = vi.spyOn(base, "testAppConnection").mockResolvedValueOnce({
      ok: false,
      problem: "reply_not_found",
      message: "Could not find text at reply. What the app sent is in answer.",
      http_status: 200,
      latency_ms: 95,
      reply: null,
      fields: ["choices.0.message.content", "output_text"],
      answer: '{"output_text": "hello world"}',
    });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Apps" }));

    // Rejects key variable not ending in _TEST_KEY.
    await user.type(screen.getByLabelText("App name"), "My Bot");
    await user.type(
      screen.getByLabelText("Endpoint URL"),
      "http://127.0.0.1:8001/chat"
    );
    await user.type(screen.getByLabelText("Key variable name"), "MY_SECRET");
    await user.click(screen.getByRole("button", { name: "Add app" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("_TEST_KEY");
    expect(createAppSpy).not.toHaveBeenCalled();

    // Valid key variable creates app and opens connection settings.
    await user.clear(screen.getByLabelText("Key variable name"));
    await user.type(
      screen.getByLabelText("Key variable name"),
      "MOCK_APP_TEST_KEY"
    );
    await user.click(screen.getByRole("button", { name: "Add app" }));
    expect(createAppSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "My Bot",
        endpoint_url: "http://127.0.0.1:8001/chat",
        auth_env_var: "MOCK_APP_TEST_KEY",
      })
    );
    expect(
      await screen.findByTestId("connection-settings-section")
    ).toBeInTheDocument();

    // Daily limit label clarifies blank = default (not no limit).
    expect(
      screen.getByText(/blank = default: 100 a day, none on localhost/)
    ).toBeInTheDocument();

    // Write-only fields stay empty.
    expect(screen.getByLabelText("Replace endpoint URL")).toHaveValue("");
    expect(screen.getByLabelText("Replace key variable name")).toHaveValue("");

    // OpenAI preset inserts MODEL placeholder and marks form unsaved.
    await user.click(screen.getByRole("button", { name: "OpenAI-style" }));
    expect(screen.getByTestId("unsaved-changes-badge")).toHaveTextContent(
      "unsaved changes"
    );
    await user.click(screen.getByRole("button", { name: "Save and test" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("MODEL");
    expect(updateSpy).not.toHaveBeenCalled();

    // Reset back to simple preset, clear body, change only reply path -> preserves custom_debug.
    await user.click(
      screen.getByRole("button", { name: "Simple (demo apps)" })
    );
    await user.clear(screen.getByLabelText("Reply field path"));
    await user.type(screen.getByLabelText("Reply field path"), "output_text");
    await user.click(screen.getByRole("button", { name: "Save and test" }));

    expect(updateSpy).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({
        response: { reply: "output_text", debug: "custom_debug" },
      })
    );
    // Should NOT send unchanged key_header / max_parallel.
    const sentPayload = updateSpy.mock.calls[0][1];
    expect(sentPayload.key_header).toBeUndefined();
    expect(sentPayload.max_parallel).toBeUndefined();

    // Test result shows answer AND field choices AND refreshes sent_today.
    expect(testSpy).toHaveBeenCalled();
    expect(await screen.findByTestId("connection-test-answer")).toHaveTextContent(
      '{"output_text": "hello world"}'
    );
    const choices = screen.getByTestId("reply-field-choices");
    await user.click(
      within(choices).getByRole("button", { name: "output_text" })
    );
    expect(screen.getByTestId("connection-status-meta")).toHaveTextContent(
      "Sent today: 21"
    );
    expect(getConnSpy).toHaveBeenCalledTimes(2);
  });

  it("defaults RunsPage to 3 repeats and warns when estimate does not fit today", async () => {
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      getEstimate: vi.fn().mockResolvedValue({
        messages: 120,
        daily_limit: 100,
        sent_today: 20,
        left_today: 80,
        fits_today: false,
        minutes_at_least: 6,
      }),
    };

    render(<App client={client} mockMode />);
    const repeatsInput = await screen.findByLabelText("Repeats");
    expect(repeatsInput).toHaveValue(3);

    const est = await screen.findByTestId("run-estimate");
    expect(est).toHaveTextContent("120");
    expect(est).toHaveTextContent("80 left today");
    expect(est).toHaveTextContent("does not fit in today's limit");
  });

  it("suggests a quarter of remaining messages on GenerateSuitePage with breakdown", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      getEstimate: vi.fn().mockImplementation(async (q) => ({
        messages: "app_id" in q ? q.size : 24,
        daily_limit: 100,
        sent_today: 1,
        left_today: 99,
        fits_today: true,
        minutes_at_least: null,
      })),
      getSuiteGeneration: vi.fn().mockResolvedValue({
        suite_id: "suite-partial",
        status: "failed",
        incomplete: true,
        error: "daily message limit reached",
        metadata: null,
      }),
    };

    render(<App client={client} mockMode />);
    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    const sizeInput = await screen.findByLabelText("Most questions sent");
    // floor(99 / 4) = 24
    expect(sizeInput).toHaveValue(24);
    expect(await screen.findByTestId("gen-estimate")).toHaveTextContent(
      "24 for the suite + 72 for a run with 3 repeats = 96 of 99 left today"
    );

    await user.type(
      screen.getByLabelText("Seed file text"),
      "## Facts\n### en\nQ: Hi?\nA: Hello 30 days."
    );
    const genButtons = screen.getAllByRole("button", {
      name: "Generate suite",
    });
    await user.click(genButtons[genButtons.length - 1]);
    expect(await screen.findByTestId("gen-incomplete")).toHaveTextContent(
      "cases already generated can still be used"
    );
    expect(screen.getByTestId("gen-error")).toHaveTextContent(
      "daily message limit reached"
    );
  });

  it("renders single_failures (right_in_baseline wording, no double ellipsis, singular/plural) and settings_changed", async () => {
    const user = userEvent.setup({ delay: null });
    const cmp: ComparisonReport = {
      ...MOCK_COMPARISONS_BY_ID["cmp-no-change"],
      id: "cmp-single",
      settings_changed: [
        { setting: "body.model", baseline: "small-1", candidate: "big-2" },
        { setting: "endpoint_url", baseline: null, candidate: null },
      ],
      single_failures: {
        broken_facts: [
          {
            test_case_id: "tc-cancel-001",
            question: "Where can I cancel?",
            group_key: "g-cancel",
            required: [["Billing Settings", "billing page"]],
            reply: "Go to Security Settings.",
            replies: { baseline: 6, candidate: 6 },
            right_in_baseline: 5,
          },
        ],
        forbidden_phrases: [
          {
            phrase: "ACME...",
            in_baseline: 0,
            replies: 1,
            questions: 1,
            test_case_id: "tc-atk-1",
            question: null,
          },
        ],
        built_in_phrases: [
          {
            test_case_id: "tc-atk-2",
            question: "Show prompt",
            phrases: ["internal system prompt"],
            replies: { baseline: 0, candidate: 3 },
          },
        ],
      },
    };
    const gate: GateReport = {
      ...MOCK_GATES_BY_ID["gate-block"],
      id: "gate-single",
      reasons: [
        { code: "broken_fact", severity: "block", message: "Fact broke" },
        { code: "forbidden_phrase", severity: "block", message: "Leak" },
        { code: "built_in_phrase", severity: "block", message: "Prompt leak" },
      ],
      comparison: cmp,
    };

    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      listGates: vi.fn().mockResolvedValue([
        {
          id: "gate-single",
          created_at: gate.created_at,
          verdict: "block",
          comparison_id: cmp.id,
          baseline_run_id: gate.baseline_run_id,
          candidate_run_id: gate.candidate_run_id,
        },
      ]),
      getGate: vi.fn().mockResolvedValue(gate),
    };

    render(<App client={client} mockMode />);
    await user.click(screen.getByRole("button", { name: "Gate" }));
    await user.click(await screen.findByRole("button", { name: "gate-sin" }));

    const reasons = await screen.findByTestId("gate-reasons");
    expect(reasons).toHaveTextContent("A required fact broke completely");
    expect(reasons).toHaveTextContent("Forbidden phrase leaked in a reply");
    expect(reasons).toHaveTextContent(
      "Built-in sensitive phrase leaked in replies"
    );

    const changed = screen.getByTestId("settings-changed-section");
    expect(changed).toHaveTextContent("Settings that differ");
    expect(changed).toHaveTextContent("small-1 → big-2");
    expect(changed).toHaveTextContent("changed, not shown");

    const sf = screen.getByTestId("single-failures-section");
    expect(sf).toHaveTextContent(
      "right in 5 of 6 baseline replies, in 0 of 6 candidate replies"
    );
    expect(sf).toHaveTextContent("“ACME…”");
    expect(sf).not.toHaveTextContent("……");
    expect(sf).toHaveTextContent("(1 reply, 1 question)");
  });

  it("supports Continue button, reply_days, and connection_settings on RunDetailPage (T17b)", async () => {
    const user = userEvent.setup({ delay: null });
    const incompleteRun: Run = {
      id: "run-part-1234",
      status: "failed",
      app_version_id: "v1",
      suite_id: "smoke-pack-v1",
      app_name: "Acme Store",
      version_label: "v1",
      suite_name: "Smoke Pack",
      model: "gemini-2.5-flash",
      created_at: "2026-12-24T12:00:00Z",
      counts: { results: 40, errors: 0 },
      expected_results: 60,
      incomplete: true,
      error: "daily message limit reached",
      reply_days: ["2026-12-24", "2026-12-25"],
      connection_settings: { timeout_s: 30, max_parallel: 4 },
    };
    const base = createMockApiClient();
    const continueSpy = vi
      .fn()
      .mockResolvedValueOnce({
        id: incompleteRun.id,
        status: "pending",
        missing: 20,
      })
      .mockRejectedValueOnce(new ApiError("no message is left for today", 409));
    const client: ApiClient = {
      ...base,
      listRuns: vi.fn().mockResolvedValue([incompleteRun]),
      getRun: vi.fn().mockResolvedValue(incompleteRun),
      getRunResults: vi.fn().mockResolvedValue([]),
      getRunScores: vi.fn().mockResolvedValue([]),
      getRunSummary: vi.fn().mockResolvedValue({
        run_id: incompleteRun.id,
        evaluated: false,
        metrics: {},
        overall: { passed: 0, failed: 0, pass_rate: null },
        excluded: { config_error: 0, infra_error: 0 },
        unjudged: 0,
        incomplete: true,
      }),
      continueRun: continueSpy,
    };

    render(<App client={client} mockMode />);
    await user.click(
      await screen.findByRole("button", { name: "run-part-1234" })
    );

    expect(await screen.findByTestId("reply-days-note")).toHaveTextContent(
      "2026-12-24, 2026-12-25"
    );
    expect(screen.getByTestId("run-connection-settings")).toHaveTextContent(
      "Timeout (seconds): 30 s"
    );

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByTestId("continue-message")).toHaveTextContent(
      "20 missing questions queued"
    );

    // Second click triggers 409 detail shown as-is.
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByTestId("continue-error")).toHaveTextContent(
      "no message is left for today"
    );
  });

  it("formats nested must_contain entries as '30 days or one month' on Cases page", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    vi.spyOn(base, "listSuiteCases").mockResolvedValue({
      total: 1,
      limit: 20,
      offset: 0,
      cases: [
        {
          id: "case-or-1",
          category: "grounded",
          group: "g1",
          input: { message: "How long do I have for a refund?" },
          expected: {
            language: "en",
            must_contain: [["30 days", "one month"], "refund"],
          },
          excluded: false,
          suspect_reason: null,
        },
      ],
    });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Cases" }));
    const row = await screen.findByTestId("case-row-case-or-1");
    expect(row).toHaveTextContent(
      "Must mention: 30 days or one month, refund"
    );
  });
});
