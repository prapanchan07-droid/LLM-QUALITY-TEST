import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, ApiError, AppConnectionSettings, createMockApiClient, formatApiError } from "../api";
import { AppsPage } from "../components/AppsPage";
import { RunDetailPage } from "../components/RunDetailPage";
import { ReportPage } from "../components/ReportPage";
import { GatePage } from "../components/GatePage";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";
import { RunsPage } from "../components/RunsPage";

describe("Plain text UI (no raw JSON)", () => {
  it("shows RunDetail debug and connection settings as plain sections", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const runs = await base.listRuns();
    const targetRun = runs[0];

    vi.spyOn(base, "getRun").mockResolvedValue({
      ...targetRun,
      connection_settings: {
        key_header: "Authorization",
        key_prefix: "Bearer",
        timeout_s: 30,
        max_parallel: 4,
      },
    });
    vi.spyOn(base, "getRunResults").mockResolvedValue([
      {
        id: "res-plain-1",
        test_case_id: "case-1",
        repeat_index: 0,
        latency_ms: 142,
        error: null,
        response: {
          text: "Shipping takes 3 days.",
          debug: {
            retrieved_chunks: [
              { id: "doc-1", text: "Standard shipping is 3 business days.", score: 0.91 },
            ],
            language: "en",
            latency_ms: 142,
            tool_calls: [
              { name: "lookup_shipping", arguments: { zip: "10001" }, result: "3 days" },
            ],
          },
        },
      },
    ]);

    render(
      <RunDetailPage
        client={base}
        runId={targetRun.id}
        onBack={() => {}}
      />
    );

    const connDetails = await screen.findByTestId("run-connection-settings");
    expect(connDetails).toHaveTextContent("Key header: Authorization");
    expect(connDetails).toHaveTextContent("Timeout (seconds): 30 s");
    expect(connDetails).not.toHaveTextContent('"key_header"');

    // Expand the result row.
    await user.click(await screen.findByRole("button", { name: /Details/i }));
    const debugSection = await screen.findByTestId("result-debug-plain");
    expect(debugSection).toHaveTextContent("Documents the bot looked up (1)");
    expect(debugSection).toHaveTextContent("Standard shipping is 3 business days.");
    expect(debugSection).toHaveTextContent("Language: en");
    expect(debugSection).toHaveTextContent("Reply time: 142 ms");
    expect(debugSection).toHaveTextContent("lookup_shipping");
    expect(debugSection).not.toHaveTextContent("Debug JSON");
    expect(debugSection).not.toHaveTextContent('"retrieved_chunks"');
  });

  it("shows ReportPage settings as readable label and value pairs", async () => {
    const base = createMockApiClient();
    const runs = await base.listRuns();
    vi.spyOn(base, "getRunReport").mockResolvedValue({
      ...(await base.getRunReport(runs[0].id)),
      settings: { repeats: 3, judge: "gemini", min_effect: 0.05 },
    });

    render(<ReportPage client={base} runId={runs[0].id} onBack={() => {}} />);

    const settings = await screen.findByTestId("report-settings-plain");
    expect(settings).toHaveTextContent("Repeats per question: 3");
    expect(settings).toHaveTextContent("Judge: gemini");
    expect(settings).not.toHaveTextContent('"repeats"');
  });

  it("preserves nested body templates and edits headers via name/value rows on AppsPage", async () => {
    const user = userEvent.setup();
    const nestedMessages = [
      { role: "system", content: "You are a helpful bot." },
      { role: "user", content: "{{question}}" },
    ];
    const initialConn: AppConnectionSettings = {
      body: {
        model: "gpt-4o-mini",
        temperature: 0.2,
        messages: nestedMessages,
      },
      request: { message: "message", language: "language" },
      response: { reply: "choices.0.message.content", debug: "debug" },
      key_header: "Authorization",
      key_prefix: "Bearer",
      headers: { "X-Client": "demo" },
      max_parallel: 4,
      requests_per_minute: null,
      timeout_s: 30,
      key_is_set: true,
      daily_limit: 100,
      sent_today: 0,
      left_today: 100,
    };

    const updateAppConnection = vi.fn().mockResolvedValue(initialConn);
    const testAppConnection = vi.fn().mockResolvedValue({
      ok: true,
      problem: null,
      message: "OK",
      http_status: 200,
      latency_ms: 80,
      reply: "Hello!",
      fields: [],
      answer: null,
    });
    const client = {
      listApps: vi.fn().mockResolvedValue([
        { id: "app-nested", name: "Nested Bot", created_at: "2026-12-01T00:00:00Z" },
      ]),
      getAppConnection: vi.fn().mockResolvedValue(initialConn),
      updateAppConnection,
      testAppConnection,
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator />);
    await user.click(await screen.findByRole("button", { name: "Connection settings" }));

    expect(await screen.findByTestId("nested-body-preserved-note")).toHaveTextContent(
      "messages"
    );
    expect(screen.getByLabelText("Header name 1")).toHaveValue("X-Client");
    expect(screen.getByLabelText("Header value 1")).toHaveValue("demo");

    // Edit model and add a header; nested messages must stay identical.
    const modelInput = screen.getByLabelText("Request model");
    await user.clear(modelInput);
    await user.type(modelInput, "gpt-4.1-mini");

    await user.click(screen.getByRole("button", { name: "Add header" }));
    await user.type(screen.getByLabelText("Header name 2"), "X-Env");
    await user.type(screen.getByLabelText("Header value 2"), "staging");

    await user.click(screen.getByRole("button", { name: "Save and test" }));
    await waitFor(() => {
      expect(updateAppConnection).toHaveBeenCalledTimes(1);
    });
    const sent = updateAppConnection.mock.calls[0][1];
    expect(sent.headers).toEqual({ "X-Client": "demo", "X-Env": "staging" });
    expect(sent.body).toEqual({
      model: "gpt-4.1-mini",
      temperature: 0.2,
      messages: nestedMessages,
    });
  });

  it("keeps null fields as null and non-text model untouched when saving Connection settings", async () => {
    const user = userEvent.setup();
    const nonTextModel = { name: "custom-model", version: 2 };
    const initialConn: AppConnectionSettings = {
      body: {
        model: nonTextModel,
        stop: null,
        max_tokens: 256,
        message: "{{question}}",
      },
      request: { message: "message", language: "language" },
      response: { reply: "reply", debug: "debug" },
      key_header: "Authorization",
      key_prefix: "Bearer",
      headers: {},
      max_parallel: 4,
      requests_per_minute: null,
      timeout_s: 30,
      key_is_set: true,
      daily_limit: 100,
      sent_today: 0,
      left_today: 100,
    };

    const updateAppConnection = vi.fn().mockResolvedValue(initialConn);
    const client = {
      listApps: vi.fn().mockResolvedValue([
        { id: "app-nulls", name: "Null Bot", created_at: "2026-12-01T00:00:00Z" },
      ]),
      getAppConnection: vi.fn().mockResolvedValue(initialConn),
      updateAppConnection,
      testAppConnection: vi.fn().mockResolvedValue({
        ok: true,
        problem: null,
        message: "OK",
        http_status: 200,
        latency_ms: 50,
        reply: "ok",
        fields: [],
        answer: null,
      }),
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator />);
    await user.click(await screen.findByRole("button", { name: "Connection settings" }));

    expect(await screen.findByTestId("nested-body-preserved-note")).toHaveTextContent(
      "model"
    );
    const maxTokensInput = screen.getByLabelText("Request max tokens");
    await user.clear(maxTokensInput);
    await user.type(maxTokensInput, "512");

    await user.click(screen.getByRole("button", { name: "Save and test" }));
    await waitFor(() => {
      expect(updateAppConnection).toHaveBeenCalledTimes(1);
    });
    expect(updateAppConnection.mock.calls[0][1].body).toEqual({
      model: nonTextModel,
      stop: null,
      max_tokens: 512,
      message: "{{question}}",
    });
  });

  it("keeps Repo analysis edits when switching tabs without using browser storage", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    render(<App client={base} mockMode />);

    await user.click(screen.getByRole("button", { name: "Repo analysis" }));
    const urlInput = await screen.findByLabelText("GitHub repository URL");
    await user.type(urlInput, "https://github.com/example/my-bot");

    await user.click(screen.getByRole("button", { name: "Runs" }));
    await user.click(screen.getByRole("button", { name: "Repo analysis" }));

    expect(screen.getByLabelText("GitHub repository URL")).toHaveValue(
      "https://github.com/example/my-bot"
    );
  });

  it("shows a fallback message for failed runs with no error and explains disabled Start run", async () => {
    const base = createMockApiClient();
    vi.spyOn(base, "listRuns").mockResolvedValue([
      {
        id: "run-failed-empty",
        status: "failed",
        app_version_id: "ver-1",
        suite_id: "suite-1",
        model: "mock",
        created_at: "2026-12-29T00:00:00Z",
        counts: { results: 0, errors: 1 },
        error: null,
      },
    ]);
    vi.spyOn(base, "listAppVersions").mockResolvedValue([]);
    vi.spyOn(base, "listAppSuites").mockResolvedValue([]);

    render(<RunsPage client={base} onSelectRun={() => {}} />);

    expect(await screen.findByTestId("run-error-run-failed-empty")).toHaveTextContent(
      "No error message recorded."
    );
    expect(
      await screen.findByText("Create a version and make a suite first.")
    ).toBeInTheDocument();
  });

  it("refreshes app list when switching back to Repo analysis, keeping edits and handling a removed app cleanly", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const listAppsSpy = vi
      .spyOn(base, "listApps")
      .mockResolvedValueOnce([
        { id: "app-a", name: "Alpha Bot", created_at: "2026-12-01T00:00:00Z" },
      ])
      .mockResolvedValueOnce([
        { id: "app-a", name: "Alpha Renamed", created_at: "2026-12-01T00:00:00Z" },
        { id: "app-b", name: "Beta Bot", created_at: "2026-12-02T00:00:00Z" },
      ])
      .mockResolvedValueOnce([
        { id: "app-b", name: "Beta Bot", created_at: "2026-12-02T00:00:00Z" },
      ]);

    const { rerender } = render(<RepoAnalysisPage client={base} active />);
    const urlInput = await screen.findByLabelText("GitHub repository URL");
    await user.type(urlInput, "https://github.com/example/keep-me");
    expect(await screen.findByRole("option", { name: /Alpha Bot/ })).toBeInTheDocument();

    // Hide and show again -> new & renamed app appears, edits & selection preserved.
    rerender(<RepoAnalysisPage client={base} active={false} />);
    rerender(<RepoAnalysisPage client={base} active />);
    expect(await screen.findByRole("option", { name: /Alpha Renamed/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Beta Bot/ })).toBeInTheDocument();
    expect(screen.getByLabelText("GitHub repository URL")).toHaveValue(
      "https://github.com/example/keep-me"
    );

    // Hide and show again when Alpha is removed -> falls back cleanly with note, clears stale drafts so they cannot be saved to Beta.
    rerender(<RepoAnalysisPage client={base} active={false} />);
    rerender(<RepoAnalysisPage client={base} active />);
    expect(await screen.findByTestId("repo-app-removed-note")).toHaveTextContent(
      "drafts and results were cleared"
    );
    expect(screen.getByLabelText("GitHub repository URL")).toHaveValue("");
    expect(listAppsSpy).toHaveBeenCalledTimes(3);
  });

  it("formats common HTTP status errors with friendly plain-English messages", () => {
    expect(formatApiError(new ApiError("", 403), "fallback")).toContain("permission");
    expect(formatApiError(new ApiError("", 404), "fallback")).toContain("not found");
    expect(formatApiError(new ApiError("HTTP 429", 429), "fallback")).toContain("Too many requests");
    expect(formatApiError(new ApiError("HTTP 502", 502), "fallback")).toContain("temporarily unavailable");
    expect(formatApiError(new ApiError("HTTP 500", 500), "fallback")).toContain("unexpected error");
    expect(formatApiError(new ApiError("Custom server reason", 409), "fallback")).toBe("Custom server reason");
  });

  it("allows adding model, max_tokens, and stream fields on a Simple app without a preset", async () => {
    const user = userEvent.setup();
    const initialConn: AppConnectionSettings = {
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
      daily_limit: 100,
      sent_today: 0,
      left_today: 100,
    };
    const client = {
      listApps: vi.fn().mockResolvedValue([
        { id: "app-simple", name: "Simple Bot", created_at: "2026-12-01T00:00:00Z" },
      ]),
      getAppConnection: vi.fn().mockResolvedValue(initialConn),
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator />);
    await user.click(await screen.findByRole("button", { name: "Connection settings" }));
    await user.click(await screen.findByRole("button", { name: "Add model field" }));
    await user.click(screen.getByRole("button", { name: "Add max tokens" }));
    await user.click(screen.getByRole("button", { name: "Add stream option" }));

    expect(screen.getByLabelText("Request model")).toBeInTheDocument();
    expect(screen.getByLabelText("Request max tokens")).toHaveValue(500);
    expect(screen.getByLabelText("Request stream")).not.toBeChecked();
  });

  it("renders plain-English labels for PR #109-#111 gate reasons and policy options without sending defaults", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const gates = await base.listGates();
    const sampleGate = await base.getGate(gates[0].id);

    vi.spyOn(base, "listGates").mockResolvedValue([gates[0]]);
    const getGateSpy = vi.spyOn(base, "getGate").mockResolvedValue({
      ...sampleGate,
      verdict: "block",
      policy: { on_app_error: "warn", on_flaky_drop: "block" },
      reasons: [
        { code: "app_error", metric: "availability", severity: "high", message: "HTTP 500 on 1 question." },
        { code: "flaky_drop", metric: "contains", severity: "high", message: "Flaky facts fell." },
        { code: "small_check_worse", metric: "not_contains", severity: "high", message: "1 secret question failed." },
      ],
    });
    const createGateSpy = vi.spyOn(base, "createGate").mockResolvedValue({
      ...sampleGate,
      verdict: "pass",
    });

    render(<GatePage client={base} />);

    // Open past gate to inspect reason labels and policy used.
    const row = await screen.findByTestId(`gate-row-${gates[0].id}`);
    await user.click(within(row).getByRole("button"));
    await waitFor(() => expect(getGateSpy).toHaveBeenCalled());

    expect(await screen.findByText("Application error on a question the baseline answered")).toBeInTheDocument();
    expect(screen.getByText("Flaky questions got worse")).toBeInTheDocument();
    expect(screen.getByText("A question got worse in a check with few questions")).toBeInTheDocument();

    const policyDetails = screen.getByTestId("gate-policy-used");
    expect(policyDetails).toHaveTextContent("On application error: warn");
    expect(policyDetails).toHaveTextContent("On flaky questions getting worse: block");

    // Policy dropdowns are present with plain labels; default "block" sends no extra policy.
    expect(screen.getByLabelText("On application error")).toHaveValue("block");
    expect(screen.getByLabelText("On flaky questions getting worse")).toHaveValue("block");

    await user.selectOptions(screen.getByLabelText("Baseline run"), "run-001");
    await user.selectOptions(
      screen.getByLabelText("Candidate run"),
      "run-errors-only"
    );
    await user.click(screen.getByRole("button", { name: "Run gate" }));
    await waitFor(() => expect(createGateSpy).toHaveBeenCalled());
    expect(createGateSpy.mock.calls[0][0].policy).toBeUndefined();
  });

  it("renders plain-English label for PR #112 untested_check reason and untested comparison field", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const gates = await base.listGates();
    const sampleGate = await base.getGate(gates[0].id);

    vi.spyOn(base, "listGates").mockResolvedValue([gates[0]]);
    vi.spyOn(base, "getGate").mockResolvedValue({
      ...sampleGate,
      verdict: "block",
      reasons: [
        {
          code: "untested_check",
          metric: "right_tool",
          severity: "high",
          message: "'right_tool' could not be tested.",
        },
      ],
      comparison: {
        ...sampleGate.comparison,
        untested: [
          { metric: "right_tool", questions: 2, error: "HTTP 500" },
        ],
      },
    });

    render(<GatePage client={base} />);
    const row = await screen.findByTestId(`gate-row-${gates[0].id}`);
    await user.click(within(row).getByRole("button"));

    expect(
      await screen.findByText("A check could not be tested")
    ).toBeInTheDocument();
    const untestedBox = screen.getByTestId("untested-checks-section");
    expect(untestedBox).toHaveTextContent("Checks that could not be tested");
    expect(untestedBox).toHaveTextContent("Right tool");
    expect(untestedBox).toHaveTextContent("all 2 questions got no reply");
    expect(untestedBox).toHaveTextContent("HTTP 500");
  });
});
