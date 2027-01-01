import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SupabaseClient } from "@supabase/supabase-js";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ApiError,
  AppConnectionSettings,
  AppListItem,
  formatApiError,
  Run,
  RunReport,
  RunSummary,
  saveAdminKey,
} from "../api";
import { App } from "../App";
import { AppsPage } from "../components/AppsPage";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { ProfilePage } from "../components/ProfilePage";
import { ReportPage } from "../components/ReportPage";
import { RunDetailPage } from "../components/RunDetailPage";
import { RunsPage } from "../components/RunsPage";

const SAMPLE_APPS: AppListItem[] = [
  { id: "app-1", name: "Acme Bot", created_at: "2026-12-26T10:00:00Z" },
];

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
  key_is_set: false,
  key_saved_at: null,
  daily_limit: 500,
  sent_today: 5,
  left_today: 495,
};

const SAMPLE_RUN: Run = {
  id: "run-429-test",
  status: "completed",
  app_version_id: "ver-1",
  suite_id: "suite-1",
  app_name: "Acme Bot",
  version_label: "v1",
  suite_name: "Main suite",
  model: null,
  created_at: "2026-12-26T10:00:00Z",
  counts: { results: 5, errors: 0 },
  expected_results: 10,
  incomplete: true,
};

const SAMPLE_SUMMARY: RunSummary = {
  run_id: SAMPLE_RUN.id,
  evaluated: true,
  metrics: {},
  overall: { passed: 5, failed: 0, pass_rate: 1 },
  excluded: { config_error: 0, infra_error: 0 },
  unjudged: 0,
};

function makeFakeSupabase(overrides: Record<string, unknown> = {}) {
  const unsubscribe = vi.fn();
  return {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: null } }),
      onAuthStateChange: vi.fn().mockReturnValue({
        data: { subscription: { unsubscribe } },
      }),
      signInWithPassword: vi.fn().mockResolvedValue({
        data: { session: { access_token: "fake-jwt-token" } },
        error: null,
      }),
      updateUser: vi.fn().mockResolvedValue({ data: {}, error: null }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
      ...overrides,
    },
  } as unknown as SupabaseClient;
}

describe("T35-T37: sign-in, operator limits, chatbot key, 429, oversized", () => {
  it("shows sign-in screen with 401 reason and no sign-up form", async () => {
    const fakeSupabase = makeFakeSupabase();
    const client = {
      getMe: vi
        .fn()
        .mockRejectedValue(new ApiError("Missing or invalid token", 401)),
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(
      <App client={client} mockMode={false} supabaseClient={fakeSupabase} />
    );

    expect(await screen.findByTestId("sign-in-screen")).toBeInTheDocument();
    expect(screen.getByTestId("sign-in-reason")).toHaveTextContent(
      "Missing or invalid token"
    );
    expect(screen.queryByText(/sign up/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/create account/i)).not.toBeInTheDocument();
  });

  it("shows set-password screen for invited users when PASSWORD_RECOVERY fires", async () => {
    const holder: { cb: ((event: string, session: unknown) => void) | null } = {
      cb: null,
    };
    const fakeSupabase = makeFakeSupabase({
      onAuthStateChange: vi.fn((cb) => {
        holder.cb = cb;
        return { data: { subscription: { unsubscribe: vi.fn() } } };
      }),
    });
    const client = {
      getMe: vi
        .fn()
        .mockRejectedValue(new ApiError("Authentication required", 401)),
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(
      <App client={client} mockMode={false} supabaseClient={fakeSupabase} />
    );
    await screen.findByTestId("sign-in-screen");
    holder.cb?.("PASSWORD_RECOVERY", {
      access_token: "invite-token",
    });

    expect(
      await screen.findByTestId("set-password-screen")
    ).toBeInTheDocument();
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
  });

  it("shows Sign out button when sign_in is true and clears data on sign out", async () => {
    const user = userEvent.setup({ delay: null });
    const fakeSupabase = makeFakeSupabase();
    const getMe = vi
      .fn()
      .mockResolvedValueOnce({
        user_id: "user-123",
        operator: false,
        sign_in: true,
      })
      .mockRejectedValue(new ApiError("You have been signed out.", 401));
    const client = {
      getMe,
      listRuns: vi.fn().mockResolvedValue([SAMPLE_RUN]),
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppVersions: vi.fn().mockResolvedValue([]),
      listAppSuites: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(
      <App client={client} mockMode={false} supabaseClient={fakeSupabase} />
    );

    const signOutBtn = await screen.findByTestId("sign-out-button");
    expect(screen.queryByLabelText("Admin key")).not.toBeInTheDocument();

    await user.click(signOutBtn);
    expect(fakeSupabase.auth.signOut).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("sign-in-screen")).toBeInTheDocument();
    expect(screen.queryByText("Acme Bot")).not.toBeInTheDocument();
  });

  it("signs this browser out when the sign-out request fails", async () => {
    const signOut = vi
      .fn()
      .mockResolvedValueOnce({ error: new Error("Failed to fetch") })
      .mockResolvedValue({ error: null });
    const fakeSupabase = makeFakeSupabase({
      getSession: vi.fn().mockResolvedValue({
        data: { session: { access_token: "fake-jwt-token" } },
      }),
      signOut,
    });
    const client = {
      getMe: vi
        .fn()
        .mockResolvedValue({ user_id: "u1", operator: false, sign_in: true }),
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;
    const user = userEvent.setup();

    render(
      <App client={client} mockMode={false} supabaseClient={fakeSupabase} />
    );
    await user.click(await screen.findByTestId("sign-out-button"));

    await waitFor(() => expect(signOut).toHaveBeenCalledTimes(2));
    expect(signOut).toHaveBeenLastCalledWith({ scope: "local" });
  });

  it("tells a deleted user so, and does not ask for a key", () => {
    expect(
      formatApiError(
        new ApiError("this account was deleted or blocked", 401),
        "fallback"
      )
    ).toBe(
      "This account was deleted or blocked. Tell the operator of this platform."
    );
    expect(formatApiError(new ApiError("wrong token", 401), "fallback")).toBe(
      "Enter the admin key"
    );
  });

  it("keeps admin key field when sign_in is false and no Supabase client exists", async () => {
    const client = {
      getMe: vi.fn().mockResolvedValue({
        user_id: null,
        operator: true,
        sign_in: false,
      }),
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(<App client={client} mockMode={false} supabaseClient={null} />);

    expect(await screen.findByLabelText("Admin key")).toBeInTheDocument();
    expect(screen.queryByTestId("sign-out-button")).not.toBeInTheDocument();
  });

  it("hides AI judge and AI options when operator is false", async () => {
    const client = {
      getRun: vi.fn().mockResolvedValue(SAMPLE_RUN),
      getRunResults: vi.fn().mockResolvedValue([]),
      getRunScores: vi.fn().mockResolvedValue([]),
      getRunSummary: vi.fn().mockResolvedValue(SAMPLE_SUMMARY),
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      listSuiteCases: vi.fn().mockResolvedValue({
        total: 0,
        limit: 50,
        offset: 0,
        cases: [],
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
        sent_today: 5,
        left_today: 495,
        fits_today: true,
        minutes_at_least: null,
      }),
    } as unknown as ApiClient;

    const { unmount } = render(
      <RunDetailPage
        client={client}
        runId={SAMPLE_RUN.id}
        operator={false}
        onBack={() => {}}
      />
    );
    await waitFor(() => {
      expect(screen.getByText("Evaluate")).toBeInTheDocument();
    });
    expect(screen.queryByText("Use AI judge")).not.toBeInTheDocument();
    unmount();

    const { unmount: unmountGen } = render(
      <GenerateSuitePage client={client} operator={false} />
    );
    await waitFor(() => {
      expect(screen.getByText("Add public attack tests")).toBeInTheDocument();
    });
    expect(
      screen.queryByText("No AI (built-in templates only)")
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Allow external AI provider/i)
    ).not.toBeInTheDocument();
    unmountGen();

    render(<ProfilePage client={client} operator={false} />);
    await waitFor(() => {
      expect(screen.getByText(/Draft/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByText(/Allow external AI provider/i)
    ).not.toBeInTheDocument();
  });

  it("handles Chatbot key save/remove, hides key var when operator=false, and limits daily limit to 2000", async () => {
    const user = userEvent.setup({ delay: null });
    const savedAt = "2026-12-26T12:00:00Z";
    const setAppKey = vi.fn().mockResolvedValue({
      ...BASE_CONN,
      key_is_set: true,
      key_saved_at: savedAt,
    });
    const deleteAppKey = vi.fn().mockResolvedValue({
      ...BASE_CONN,
      key_is_set: false,
      key_saved_at: null,
    });
    const appItems = [...SAMPLE_APPS];
    const createApp = vi.fn().mockImplementation(async (payload) => {
      appItems.unshift({
        id: "app-new",
        name: payload.name,
        created_at: "2026-12-26T12:00:00Z",
      });
      return { id: "app-new" };
    });

    const client = {
      listApps: vi.fn().mockImplementation(async () => [...appItems]),
      getAppConnection: vi.fn().mockResolvedValue(BASE_CONN),
      createApp,
      setAppKey,
      deleteAppKey,
      updateAppConnection: vi.fn().mockResolvedValue(BASE_CONN),
      testAppConnection: vi.fn().mockResolvedValue({
        ok: false,
        problem: "reply_too_large",
        message: "The reply was over 1,000,000 bytes.",
        http_status: 200,
        latency_ms: 120,
        reply: null,
        fields: [],
        answer: null,
      }),
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator={false} />);
    await waitFor(() => {
      expect(screen.getByText("Acme Bot")).toBeInTheDocument();
    });

    // Key variable field is hidden for non-operator
    expect(
      screen.queryByLabelText("Key variable name")
    ).not.toBeInTheDocument();

    // Daily limit > 2000 is blocked
    await user.type(screen.getByLabelText("App name"), "Too Big Bot");
    await user.type(
      screen.getByLabelText("Endpoint URL"),
      "https://example.com/chat"
    );
    await user.type(screen.getByLabelText("Daily message limit"), "2500");
    await user.click(screen.getByText("Add app"));
    expect(
      await screen.findByText(/cannot exceed 2000/i)
    ).toBeInTheDocument();
    expect(createApp).not.toHaveBeenCalled();

    // Valid app without auth_env_var works
    await user.clear(screen.getByLabelText("Daily message limit"));
    await user.type(screen.getByLabelText("Daily message limit"), "500");
    await user.click(screen.getByText("Add app"));
    await waitFor(() => {
      expect(createApp).toHaveBeenCalledWith({
        name: "Too Big Bot",
        endpoint_url: "https://example.com/chat",
        daily_limit: 500,
      });
    });

    // Chatbot key save clears field and shows key_saved_at
    const keyInput = await screen.findByLabelText("Chatbot key");
    await user.type(keyInput, "super-secret-value-123");
    await user.click(screen.getByText("Save key"));
    await waitFor(() => {
      expect(setAppKey).toHaveBeenCalledWith(
        "app-new",
        "super-secret-value-123"
      );
    });
    expect(keyInput).toHaveValue("");
    expect(screen.getByTestId("key-saved-at")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("super-secret-value-123");

    // Remove key
    await user.click(screen.getByText("Remove key"));
    await waitFor(() => {
      expect(deleteAppKey).toHaveBeenCalledWith("app-new");
    });
    expect(screen.getByText("missing")).toBeInTheDocument();

    // reply_too_large displayed clearly
    await user.click(screen.getByText("Save and test"));
    expect(
      await screen.findByText(/reply too large — over 1 MB/i)
    ).toBeInTheDocument();
  });

  it("shows 429 detail when starting or continuing a run, and oversized errors on ReportPage", async () => {
    const user = userEvent.setup({ delay: null });
    const limitMsg = "You already have 2 runs pending or running.";
    const client = {
      listRuns: vi.fn().mockResolvedValue([SAMPLE_RUN]),
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppVersions: vi
        .fn()
        .mockResolvedValue([{ id: "ver-1", label: "v1", notes: "" }]),
      listAppSuites: vi.fn().mockResolvedValue([
        {
          id: "suite-1",
          name: "Main suite",
          generation_status: "done",
          cases: { included: 10, excluded: 0 },
          created_at: "2026-12-26T09:00:00Z",
        },
      ]),
      getEstimate: vi.fn().mockResolvedValue({
        messages: 30,
        daily_limit: 500,
        sent_today: 5,
        left_today: 495,
        fits_today: true,
        minutes_at_least: null,
      }),
      createRun: vi.fn().mockRejectedValue(new ApiError(limitMsg, 429)),
      continueRun: vi.fn().mockRejectedValue(new ApiError(limitMsg, 429)),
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
      getRunReport: vi.fn().mockResolvedValue({
        sentences: [],
        run_id: SAMPLE_RUN.id,
        headline: {
          name: "Overall",
          questions: {
            total: 1,
            always_right: 0,
            sometimes_right: 0,
            never_right: 1,
            held_back: 0,
            not_tested: 0,
          },
          replies: { right: 0, total: 1, held_back: 0 },
          groups: 1,
          share: 0,
          range: [0, 1],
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
          oversized: 2,
          timeouts: 0,
          config_errors: 0,
          infra_errors: 0,
          without_result: 0,
        },
        response_times: null,
        settings: {},
      } satisfies RunReport),
    } as unknown as ApiClient;

    const { unmount } = render(
      <RunsPage client={client} onSelectRun={() => {}} />
    );
    await waitFor(() => {
      expect(screen.getByText("Start run")).toBeEnabled();
    });
    await user.click(screen.getByText("Start run"));
    expect(await screen.findByText(new RegExp(limitMsg))).toBeInTheDocument();
    unmount();

    const { unmount: unmountDetail } = render(
      <RunDetailPage client={client} runId={SAMPLE_RUN.id} onBack={() => {}} />
    );
    await waitFor(() => {
      expect(screen.getByText("Continue")).toBeEnabled();
    });
    await user.click(screen.getByText("Continue"));
    expect(
      await screen.findByText(new RegExp(limitMsg))
    ).toBeInTheDocument();
    unmountDetail();

    render(
      <ReportPage client={client} runId={SAMPLE_RUN.id} onBack={() => {}} />
    );
    expect(
      await screen.findByTestId("report-errors-oversized")
    ).toHaveTextContent("2 oversized replies (>1 MB)");
  });

  it("lets local user type full admin key before applying (no Supabase) and shows refusal reason", async () => {
    const user = userEvent.setup({ delay: null });
    saveAdminKey("");
    window.sessionStorage.clear();
    const getMe = vi
      .fn()
      .mockRejectedValueOnce(new ApiError("Missing admin key", 401))
      .mockRejectedValueOnce(new ApiError("Wrong admin key", 401))
      .mockResolvedValueOnce({
        user_id: null,
        operator: true,
        sign_in: false,
      });

    const client = {
      getMe,
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(<App client={client} mockMode={false} supabaseClient={null} />);

    expect(await screen.findByTestId("sign-in-reason")).toHaveTextContent(
      "Missing admin key"
    );
    const input = screen.getByLabelText("Admin key");

    // Typing one character at a time must NOT re-run GET /me or unmount the field.
    await user.type(input, "bad-key-123");
    expect(getMe).toHaveBeenCalledTimes(1);
    expect(input).toHaveValue("bad-key-123");

    // Apply via button; refused key keeps screen in place and shows the API reason.
    await user.click(screen.getByRole("button", { name: "Apply key" }));
    await waitFor(() => {
      expect(getMe).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByTestId("sign-in-reason")).toHaveTextContent(
      "Wrong admin key"
    );
    expect(window.sessionStorage.getItem("qe_admin_key")).toBe("bad-key-123");

    // Replace with valid key and submit with Enter.
    await user.clear(input);
    await user.type(input, "full-valid-admin-key{Enter}");
    await waitFor(() => {
      expect(getMe).toHaveBeenCalledTimes(3);
    });
    expect(window.sessionStorage.getItem("qe_admin_key")).toBe(
      "full-valid-admin-key"
    );
    expect(await screen.findByTestId("sign-in-screen").catch(() => null)).toBeNull();
  });

  it("offers local admin key below email form when Supabase is configured and accepts full typed key", async () => {
    const user = userEvent.setup({ delay: null });
    saveAdminKey("");
    window.sessionStorage.clear();
    const fakeSupabase = makeFakeSupabase();
    const getMe = vi
      .fn()
      .mockRejectedValueOnce(new ApiError("Sign-in is off; enter admin key", 401))
      .mockResolvedValueOnce({
        user_id: null,
        operator: true,
        sign_in: false,
      });

    const client = {
      getMe,
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(
      <App client={client} mockMode={false} supabaseClient={fakeSupabase} />
    );

    expect(await screen.findByTestId("sign-in-screen")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByTestId("local-admin-key-form")).toHaveTextContent(
      /For local setup/i
    );

    const keyInput = screen.getByLabelText("Admin key");
    await user.type(keyInput, "local-key-abcdef");
    expect(getMe).toHaveBeenCalledTimes(1);
    expect(keyInput).toHaveValue("local-key-abcdef");

    await user.click(screen.getByRole("button", { name: "Apply key" }));
    await waitFor(() => {
      expect(getMe).toHaveBeenCalledTimes(2);
    });
    expect(window.sessionStorage.getItem("qe_admin_key")).toBe(
      "local-key-abcdef"
    );
    expect(screen.queryByTestId("sign-in-screen")).not.toBeInTheDocument();
  });
});
