import {
  MOCK_APP_LIST,
  MOCK_CASES_BY_SUITE,
  MOCK_COMPARISONS_BY_ID,
  MOCK_COMPARISON_LIST,
  MOCK_GATES_BY_ID,
  MOCK_GATE_LIST,
  MOCK_RESULTS_BY_RUN,
  MOCK_RUNS,
  MOCK_SCORES_BY_RUN,
  MOCK_SUITES_BY_APP,
  MOCK_SUITE_GENERATIONS,
  MOCK_SUMMARIES_BY_RUN,
  MOCK_VERSIONS_BY_APP,
} from "../mocks/data";
import {
  ApiClient,
  AppConnectionSettings,
  AppFact,
  AppListItem,
  AppProfile,
  AppProfileAbout,
  AppVersionItem,
  ComparisonListItem,
  ComparisonReport,
  ConnectionTestRequest,
  ConnectionTestResult,
  ContinueRunResponse,
  CorrectionItem,
  CorrectionsListResponse,
  CreateAppRequest,
  CreateAppVersionRequest,
  CreateComparisonRequest,
  CreateCorrectionRequest,
  CreateFinalCheckRequest,
  CreateGateRequest,
  CreateRunRequest,
  CreateRunResponse,
  EstimateQuery,
  EstimateResponse,
  EvaluateRunResponse,
  FinalCheckDetail,
  FinalCheckOverview,
  GateListItem,
  GateReport,
  GenerateSuiteRequest,
  GenerateSuiteResponse,
  IdResponse,
  ListSuiteCasesOptions,
  MeResponse,
  ProfileConfirmResponse,
  ProfileDraftRequest,
  ProfileDraftResponse,
  RepoAiJobStatus,
  RepoAiPreviewResponse,
  RepoAiStartRequest,
  RepoAiStartResponse,
  RepoAnalysisResponse,
  RepoTakeRequest,
  RepoTakeResponse,
  Run,
  RunReport,
  RunResult,
  RunSummary,
  ScoreRow,
  SuiteCasesResponse,
  SuiteGenerationStatus,
  SuiteListItem,
  UpdateAppConnectionRequest,
} from "./types";

const DEFAULT_API_URL = "http://127.0.0.1:8000";
export const ADMIN_KEY_STORAGE_KEY = "qe_admin_key";
export const SLOW_REQUEST_TIMEOUT_MS = 120_000;
export const DEFAULT_REQUEST_TIMEOUT_MS = 60_000;

let inMemoryAdminKey = "";

export function loadAdminKey(): string {
  if (inMemoryAdminKey) return inMemoryAdminKey;
  try {
    const stored = window.sessionStorage.getItem(ADMIN_KEY_STORAGE_KEY);
    if (stored) {
      inMemoryAdminKey = stored;
      return stored;
    }
  } catch {
    // sessionStorage unavailable
  }
  return "";
}

export function saveAdminKey(key: string): void {
  inMemoryAdminKey = key.trim();
  try {
    if (inMemoryAdminKey) {
      window.sessionStorage.setItem(ADMIN_KEY_STORAGE_KEY, inMemoryAdminKey);
    } else {
      window.sessionStorage.removeItem(ADMIN_KEY_STORAGE_KEY);
    }
  } catch {
    // sessionStorage unavailable
  }
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_URL;
  return (configured && configured.trim()) || DEFAULT_API_URL;
}

export function isMockMode(): boolean {
  return String(import.meta.env.VITE_USE_MOCK).toLowerCase() === "true";
}

export class ApiError extends Error {
  status: number;
  retryAt?: string | null;

  constructor(message: string, status: number, retryAt?: string | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAt = retryAt ?? null;
  }
}

export function formatApiError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      // Signing in again would not help, and there is no key to enter.
      if (err.message.includes("account was deleted or blocked")) {
        return "This account was deleted or blocked. Tell the operator of this platform.";
      }
      return "Enter the admin key";
    }
    const lower = err.message.toLowerCase();
    if (err.status === 503 && lower.includes("database timed out")) {
      return "The database took too long to respond. Please wait a moment and retry.";
    }
    if (err.status === 503 && lower.includes("database unavailable")) {
      return "The database is temporarily unavailable. Please wait a moment and retry.";
    }
    if (lower.includes("qe_operator_id") || lower.includes("admin key has no account")) {
      return "The admin key is not linked to an account yet. Ask the server owner to set QE_OPERATOR_ID.";
    }
    if (lower.includes("this app is archived")) {
      return "This app is archived. Restore it on the Apps page before starting new runs or making changes.";
    }
    const dailyLimitMatch = err.message.match(/daily_limit can be at most\s+(\d+)/i);
    if (dailyLimitMatch) {
      return `Daily message limit cannot be higher than ${dailyLimitMatch[1]}.`;
    }
    const tooManyRunsMatch = err.message.match(
      /you have (\d+) runs going, and at most (\d+) may go at once/i
    );
    if (tooManyRunsMatch) {
      return `You already have ${tooManyRunsMatch[1]} active runs (limit: ${tooManyRunsMatch[2]} at once). Wait for one to finish and try again.`;
    }
    const tooManyGenMatch = err.message.match(
      /you have (\d+) test suites? being made, and at most (\d+) may be made at once/i
    );
    if (tooManyGenMatch) {
      return `You already have ${tooManyGenMatch[1]} test suite(s) being generated (limit: ${tooManyGenMatch[2]} at once). Wait for it to finish and try again.`;
    }
    if (err.status === 403 && !err.message) {
      return "You do not have permission to perform this action.";
    }
    if (err.status === 404 && !err.message) {
      return "The requested item was not found.";
    }
    if (err.status === 429 && !err.message) {
      return "Too many requests right now. Please wait a moment and try again.";
    }
    if (err.status >= 500 && !err.message) {
      return "The server hit an unexpected error. Please try again shortly.";
    }
    if (
      err.message &&
      !/^HTTP \d{3}/.test(err.message)
    ) {
      return err.message;
    }
    if (err.status === 502 || err.status === 503 || err.status === 504) {
      return `The server is temporarily unavailable (${err.message}). Please wait a moment and retry.`;
    }
    if (err.status === 429) {
      return `Too many requests right now (${err.message}). Please wait a moment and try again.`;
    }
    if (err.status >= 500) {
      return `The server hit an unexpected error (${err.message}). Please try again shortly.`;
    }
  }
  if (err instanceof Error) {
    if (/failed to fetch|networkerror|load failed/i.test(err.message)) {
      return "Could not reach the API server. Make sure it is running and try again.";
    }
    return err.message;
  }
  return fallback;
}

function buildAuthHeaders(getAdminKey: () => string): Record<string, string> {
  const key = getAdminKey().trim();
  return key ? { Authorization: `Bearer ${key}` } : {};
}

async function requestJson<T>(
  baseUrl: string,
  path: string,
  getAdminKey: () => string,
  init?: RequestInit,
  timeoutMs: number = DEFAULT_REQUEST_TIMEOUT_MS
): Promise<T> {
  const url = `${baseUrl.replace(/\/$/, "")}${path}`;
  const controller = timeoutMs ? new AbortController() : undefined;
  const timer =
    controller && timeoutMs
      ? window.setTimeout(() => controller.abort(), timeoutMs)
      : undefined;
  try {
    const response = await fetch(url, {
      ...init,
      signal: controller?.signal ?? init?.signal,
      headers: {
        "Content-Type": "application/json",
        ...buildAuthHeaders(getAdminKey),
        ...(init?.headers ?? {}),
      },
    });
    if (!response.ok) {
      let detail =
        response.status === 401
          ? "Enter the admin key"
          : `Request failed with status ${response.status}`;
      let retryAt: string | null = null;
      try {
        const data = await response.json();
        if (data && typeof data.retry_at === "string" && data.retry_at.trim()) {
          retryAt = data.retry_at;
        }
        if (data && typeof data.detail === "string" && data.detail.trim()) {
          detail = data.detail;
        } else if (data && Array.isArray(data.detail)) {
          detail = data.detail
            .map((item: { msg?: string; loc?: unknown[] }) => {
              const loc = Array.isArray(item?.loc)
                ? item.loc.map(String).join(".")
                : "";
              const msg = typeof item?.msg === "string" ? item.msg : JSON.stringify(item);
              return loc ? `${loc}: ${msg}` : msg;
            })
            .join("; ");
        }
      } catch {
        // Keep default status message.
      }
      throw new ApiError(detail, response.status, retryAt);
    }
    return (await response.json()) as T;
  } catch (err: unknown) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new ApiError(
        "Request timed out after 120 seconds. The server may still be working and the result will appear in the past list.",
        408
      );
    }
    throw err;
  } finally {
    if (timer !== undefined) {
      window.clearTimeout(timer);
    }
  }
}

export function createHttpApiClient(
  baseUrl: string = getApiBaseUrl(),
  getAdminKey: () => string = loadAdminKey
): ApiClient {
  return {
    getMe(): Promise<MeResponse> {
      return requestJson<MeResponse>(baseUrl, "/me", getAdminKey);
    },
    listApps(limit = 200, includeArchived = false): Promise<AppListItem[]> {
      const params = new URLSearchParams({ limit: String(limit) });
      if (includeArchived) params.set("include_archived", "true");
      return requestJson<AppListItem[]>(
        baseUrl,
        `/apps?${params.toString()}`,
        getAdminKey
      );
    },
    archiveApp(appId: string): Promise<{ id: string; archived_at: string | null }> {
      return requestJson<{ id: string; archived_at: string | null }>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/archive`,
        getAdminKey,
        { method: "POST" }
      );
    },
    restoreApp(appId: string): Promise<{ id: string; archived_at: string | null }> {
      return requestJson<{ id: string; archived_at: string | null }>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/restore`,
        getAdminKey,
        { method: "POST" }
      );
    },
    listAppVersions(appId: string): Promise<AppVersionItem[]> {
      return requestJson<AppVersionItem[]>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/versions`,
        getAdminKey
      );
    },
    listAppSuites(appId: string): Promise<SuiteListItem[]> {
      return requestJson<SuiteListItem[]>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/suites`,
        getAdminKey
      );
    },
    listSuiteCases(
      suiteId: string,
      options?: ListSuiteCasesOptions
    ): Promise<SuiteCasesResponse> {
      const params = new URLSearchParams();
      if (typeof options?.excluded === "boolean") {
        params.set("excluded", String(options.excluded));
      }
      params.set("limit", String(options?.limit ?? 50));
      params.set("offset", String(options?.offset ?? 0));
      return requestJson<SuiteCasesResponse>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/cases?${params.toString()}`,
        getAdminKey
      );
    },
    createApp(payload: CreateAppRequest): Promise<IdResponse> {
      return requestJson<IdResponse>(baseUrl, "/apps", getAdminKey, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    getAppConnection(appId: string): Promise<AppConnectionSettings> {
      return requestJson<AppConnectionSettings>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/connection`,
        getAdminKey
      );
    },
    updateAppConnection(
      appId: string,
      payload: UpdateAppConnectionRequest
    ): Promise<AppConnectionSettings> {
      return requestJson<AppConnectionSettings>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/connection`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    },
    setAppKey(appId: string, key: string): Promise<AppConnectionSettings> {
      return requestJson<AppConnectionSettings>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/key`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify({ key }),
        }
      );
    },
    deleteAppKey(appId: string): Promise<AppConnectionSettings> {
      return requestJson<AppConnectionSettings>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/key/delete`,
        getAdminKey,
        {
          method: "POST",
        }
      );
    },
    testAppConnection(
      appId: string,
      payload?: ConnectionTestRequest,
      options?: { timeoutS?: number }
    ): Promise<ConnectionTestResult> {
      const timeoutMs = Math.max(
        DEFAULT_REQUEST_TIMEOUT_MS,
        ((options?.timeoutS ?? 30) + 15) * 1000
      );
      return requestJson<ConnectionTestResult>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/connection/test`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload ?? {}),
        },
        timeoutMs
      );
    },
    getEstimate(query: EstimateQuery): Promise<EstimateResponse> {
      const params = new URLSearchParams();
      if ("app_id" in query && "discovery" in query) {
        params.set("app_id", query.app_id);
        params.set("discovery", "true");
      } else if ("app_id" in query) {
        params.set("app_id", query.app_id);
        params.set("size", String(query.size));
      } else {
        params.set("suite_id", query.suite_id);
        params.set("repeats", String(query.repeats));
      }
      return requestJson<EstimateResponse>(
        baseUrl,
        `/estimate?${params.toString()}`,
        getAdminKey
      );
    },
    getAppProfile(appId: string): Promise<AppProfile> {
      return requestJson<AppProfile>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile`,
        getAdminKey
      );
    },
    updateAppProfile(
      appId: string,
      payload: Partial<AppProfileAbout>
    ): Promise<AppProfile> {
      return requestJson<AppProfile>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile`,
        getAdminKey,
        { method: "POST", body: JSON.stringify(payload) }
      );
    },
    draftAppProfile(
      appId: string,
      payload: ProfileDraftRequest
    ): Promise<ProfileDraftResponse> {
      return requestJson<ProfileDraftResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile/draft`,
        getAdminKey,
        { method: "POST", body: JSON.stringify(payload) },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    confirmAppProfile(
      appId: string,
      payload: { about?: boolean; facts?: "all" | string[] }
    ): Promise<ProfileConfirmResponse> {
      return requestJson<ProfileConfirmResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile/confirm`,
        getAdminKey,
        { method: "POST", body: JSON.stringify(payload) }
      );
    },
    addAppFact(
      appId: string,
      payload: {
        question: string;
        answer: string;
        required?: Array<string | string[]>;
        language?: string;
        confirmed?: boolean;
      }
    ): Promise<AppFact> {
      return requestJson<AppFact>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile/facts`,
        getAdminKey,
        { method: "POST", body: JSON.stringify(payload) }
      );
    },
    updateAppFact(
      appId: string,
      factId: string,
      payload: {
        question?: string;
        answer?: string;
        required?: Array<string | string[]>;
        language?: string;
        confirmed?: boolean;
      }
    ): Promise<AppFact> {
      return requestJson<AppFact>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile/facts/${encodeURIComponent(
          factId
        )}`,
        getAdminKey,
        { method: "POST", body: JSON.stringify(payload) }
      );
    },
    deleteAppFact(appId: string, factId: string): Promise<unknown> {
      return requestJson<unknown>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/profile/facts/${encodeURIComponent(
          factId
        )}/delete`,
        getAdminKey,
        { method: "POST" }
      );
    },
    createAppVersion(
      appId: string,
      payload: CreateAppVersionRequest
    ): Promise<IdResponse> {
      return requestJson<IdResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/versions`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    },
    createRun(payload: CreateRunRequest): Promise<CreateRunResponse> {
      return requestJson<CreateRunResponse>(baseUrl, "/runs", getAdminKey, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    continueRun(runId: string): Promise<ContinueRunResponse> {
      return requestJson<ContinueRunResponse>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/continue`,
        getAdminKey,
        { method: "POST" }
      );
    },
    listRuns(): Promise<Run[]> {
      return requestJson<Run[]>(baseUrl, "/runs", getAdminKey);
    },
    getRun(runId: string): Promise<Run> {
      return requestJson<Run>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}`,
        getAdminKey
      );
    },
    getRunResults(runId: string): Promise<RunResult[]> {
      return requestJson<RunResult[]>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/results`,
        getAdminKey
      );
    },
    async evaluateRun(
      runId: string,
      options?: {
        judge?: boolean;
        allowExternalLlm?: boolean;
        judgeBy?: "gemini" | "claude";
        allowClaude?: boolean;
      }
    ): Promise<EvaluateRunResponse> {
      const judge = options?.judge ?? false;
      const allowExternalLlm = options?.allowExternalLlm ?? false;
      const judgeBy = options?.judgeBy ?? "gemini";
      const allowClaude = options?.allowClaude ?? false;
      const params = new URLSearchParams({ judge: judge ? "true" : "false" });
      if (judge && allowExternalLlm) {
        params.set("allow_external_llm", "true");
        if (judgeBy === "claude") {
          params.set("judge_by", "claude");
          if (allowClaude) {
            params.set("allow_claude", "true");
          }
        }
      }
      const url = `${baseUrl.replace(/\/$/, "")}/runs/${encodeURIComponent(
        runId
      )}/evaluate?${params.toString()}`;
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...buildAuthHeaders(getAdminKey),
        },
      });
      if (!response.ok) {
        let detail =
          response.status === 401
            ? "Enter the admin key"
            : `Request failed with status ${response.status}`;
        try {
          const data = await response.json();
          if (response.status !== 401 && data && typeof data.detail === "string") {
            detail = data.detail;
          }
        } catch {
          // Keep default message.
        }
        throw new ApiError(detail, response.status);
      }
      if (response.status === 202 || response.status === 204) {
        try {
          const data = await response.json();
          if (data && typeof data.id === "string") {
            return {
              id: data.id,
              judge: typeof data.judge === "boolean" ? data.judge : judge,
            };
          }
        } catch {
          // Empty 202 body is valid.
        }
        return { id: runId, judge };
      }
      return (await response.json()) as EvaluateRunResponse;
    },
    getRunScores(runId: string): Promise<ScoreRow[]> {
      return requestJson<ScoreRow[]>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/scores`,
        getAdminKey
      );
    },
    getRunSummary(runId: string): Promise<RunSummary> {
      return requestJson<RunSummary>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/summary`,
        getAdminKey
      );
    },
    listRunCorrections(runId: string): Promise<CorrectionsListResponse> {
      return requestJson<CorrectionsListResponse>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/corrections`,
        getAdminKey
      );
    },
    createRunCorrection(
      runId: string,
      payload: CreateCorrectionRequest
    ): Promise<CorrectionItem> {
      return requestJson<CorrectionItem>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/corrections`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    },
    deleteRunCorrection(
      runId: string,
      payload: { result_id: string; metric: string }
    ): Promise<unknown> {
      return requestJson<unknown>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/corrections/delete`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    },
    listFinalChecks(suiteId: string): Promise<FinalCheckOverview> {
      return requestJson<FinalCheckOverview>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/final-check`,
        getAdminKey
      );
    },
    runFinalCheck(
      suiteId: string,
      payload: CreateFinalCheckRequest
    ): Promise<FinalCheckDetail> {
      return requestJson<FinalCheckDetail>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/final-check`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    getFinalCheck(
      suiteId: string,
      checkId: string
    ): Promise<FinalCheckDetail> {
      return requestJson<FinalCheckDetail>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/final-check/${encodeURIComponent(
          checkId
        )}`,
        getAdminKey
      );
    },
    getRunReport(runId: string): Promise<RunReport> {
      return requestJson<RunReport>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/report`,
        getAdminKey,
        undefined,
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    async fetchRunReportBlob(
      runId: string,
      format: "html" | "csv"
    ): Promise<Blob> {
      const url = `${baseUrl.replace(/\/$/, "")}/runs/${encodeURIComponent(
        runId
      )}/report.${format}`;
      const response = await fetch(url, {
        method: "GET",
        headers: buildAuthHeaders(getAdminKey),
      });
      if (!response.ok) {
        let detail =
          response.status === 401
            ? "Enter the admin key"
            : `Request failed with status ${response.status}`;
        try {
          const data = await response.json();
          if (response.status !== 401 && data && typeof data.detail === "string") {
            detail = data.detail;
          }
        } catch {
          // keep default message
        }
        throw new ApiError(detail, response.status);
      }
      return await response.blob();
    },
    setCaseQuestionWrong(
      suiteId: string,
      caseId: string,
      questionWrong: boolean
    ): Promise<unknown> {
      return requestJson<unknown>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/cases/${encodeURIComponent(
          caseId
        )}/question`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify({ question_wrong: questionWrong }),
        }
      );
    },
    createComparison(
      payload: CreateComparisonRequest
    ): Promise<ComparisonReport> {
      return requestJson<ComparisonReport>(
        baseUrl,
        "/comparisons",
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    listComparisons(limit = 50): Promise<ComparisonListItem[]> {
      return requestJson<ComparisonListItem[]>(
        baseUrl,
        `/comparisons?limit=${encodeURIComponent(String(limit))}`,
        getAdminKey
      );
    },
    getComparison(comparisonId: string): Promise<ComparisonReport> {
      return requestJson<ComparisonReport>(
        baseUrl,
        `/comparisons/${encodeURIComponent(comparisonId)}`,
        getAdminKey
      );
    },
    createGate(payload: CreateGateRequest): Promise<GateReport> {
      return requestJson<GateReport>(
        baseUrl,
        "/gate",
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    listGates(limit = 50): Promise<GateListItem[]> {
      return requestJson<GateListItem[]>(
        baseUrl,
        `/gate?limit=${encodeURIComponent(String(limit))}`,
        getAdminKey
      );
    },
    getGate(gateId: string): Promise<GateReport> {
      return requestJson<GateReport>(
        baseUrl,
        `/gate/${encodeURIComponent(gateId)}`,
        getAdminKey
      );
    },
    createAgentSuite(
      appId: string,
      pack: Record<string, unknown>
    ): Promise<{ suite_id: string; cases: number }> {
      return requestJson<{ suite_id: string; cases: number }>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/agent-suite`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(pack),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    createConversationSuite(
      appId: string,
      pack: Record<string, unknown>
    ): Promise<{ suite_id: string; cases: number; warning?: string | null }> {
      return requestJson<{
        suite_id: string;
        cases: number;
        warning?: string | null;
      }>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/conversation-suite`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(pack),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    importRecording(
      appId: string,
      payload: {
        filename: string;
        content_base64: string;
        version_label: string;
        suite_name?: string;
        suite_id?: string;
      }
    ): Promise<{
      run_id: string;
      suite_id: string;
      version_id: string;
      results: number;
      warnings: string[];
    }> {
      return requestJson(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/imports`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    generateSuite(
      appId: string,
      payload: GenerateSuiteRequest
    ): Promise<GenerateSuiteResponse> {
      return requestJson<GenerateSuiteResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/generate-suite`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    getSuiteGeneration(suiteId: string): Promise<SuiteGenerationStatus> {
      return requestJson<SuiteGenerationStatus>(
        baseUrl,
        `/suites/${encodeURIComponent(suiteId)}/generation`,
        getAdminKey
      );
    },
    analyseRepository(
      appId: string,
      url: string
    ): Promise<RepoAnalysisResponse> {
      return requestJson<RepoAnalysisResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/repo-analysis`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify({ url }),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    takeRepoFindings(
      appId: string,
      payload: RepoTakeRequest
    ): Promise<RepoTakeResponse> {
      return requestJson<RepoTakeResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/repo-analysis/take`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    previewRepoAi(appId: string, url: string): Promise<RepoAiPreviewResponse> {
      return requestJson<RepoAiPreviewResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/repo-analysis/ai/preview`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify({ url }),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    startRepoAi(
      appId: string,
      payload: RepoAiStartRequest
    ): Promise<RepoAiStartResponse> {
      return requestJson<RepoAiStartResponse>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/repo-analysis/ai`,
        getAdminKey,
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        SLOW_REQUEST_TIMEOUT_MS
      );
    },
    getRepoAiJob(appId: string, jobId: string): Promise<RepoAiJobStatus> {
      return requestJson<RepoAiJobStatus>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/repo-analysis/ai/${encodeURIComponent(
          jobId
        )}`,
        getAdminKey
      );
    },
  };
}

export function createMockApiClient(): ApiClient {
  let appCounter = 1;
  let versionCounter = 1;
  const runs: Run[] = [...MOCK_RUNS];
  const resultsByRun: Record<string, RunResult[]> = { ...MOCK_RESULTS_BY_RUN };
  const scoresByRun: Record<string, ScoreRow[]> = { ...MOCK_SCORES_BY_RUN };
  const summariesByRun: Record<string, RunSummary> = {
    ...MOCK_SUMMARIES_BY_RUN,
  };
  const comparisonList: ComparisonListItem[] = [...MOCK_COMPARISON_LIST];
  const comparisonsById: Record<string, ComparisonReport> = {
    ...MOCK_COMPARISONS_BY_ID,
  };
  const gateList: GateListItem[] = [...MOCK_GATE_LIST];
  const gatesById: Record<string, GateReport> = { ...MOCK_GATES_BY_ID };
  const suiteGenerations: Record<string, SuiteGenerationStatus> = {
    ...MOCK_SUITE_GENERATIONS,
  };
  const apps: AppListItem[] = [...MOCK_APP_LIST];

  return {
    async getMe(): Promise<MeResponse> {
      return { user_id: null, operator: true, sign_in: false };
    },
    async listApps(_limit = 200, includeArchived = false): Promise<AppListItem[]> {
      return apps.filter((a) => includeArchived || !a.archived_at);
    },
    async archiveApp(appId: string): Promise<{ id: string; archived_at: string | null }> {
      const idx = apps.findIndex((a) => a.id === appId);
      if (idx === -1) throw new ApiError("app not found", 404);
      const archivedAt = apps[idx].archived_at ?? new Date().toISOString();
      apps[idx] = { ...apps[idx], archived_at: archivedAt };
      return { id: appId, archived_at: archivedAt };
    },
    async restoreApp(appId: string): Promise<{ id: string; archived_at: string | null }> {
      const idx = apps.findIndex((a) => a.id === appId);
      if (idx === -1) throw new ApiError("app not found", 404);
      apps[idx] = { ...apps[idx], archived_at: null };
      return { id: appId, archived_at: null };
    },
    async listAppVersions(appId: string): Promise<AppVersionItem[]> {
      return [...(MOCK_VERSIONS_BY_APP[appId] ?? [])];
    },
    async listAppSuites(appId: string): Promise<SuiteListItem[]> {
      return [...(MOCK_SUITES_BY_APP[appId] ?? [])];
    },
    async listSuiteCases(
      suiteId: string,
      options?: ListSuiteCasesOptions
    ): Promise<SuiteCasesResponse> {
      const all = MOCK_CASES_BY_SUITE[suiteId] ?? [];
      const filtered =
        typeof options?.excluded === "boolean"
          ? all.filter((c) => c.excluded === options.excluded)
          : all;
      const limit = options?.limit ?? 50;
      const offset = options?.offset ?? 0;
      return {
        total: filtered.length,
        limit,
        offset,
        cases: filtered.slice(offset, offset + limit),
      };
    },
    async createApp(payload: CreateAppRequest): Promise<IdResponse> {
      appCounter += 1;
      const id = `app-${appCounter}`;
      apps.unshift({
        id,
        name: payload.name,
        created_at: new Date().toISOString(),
      });
      return { id };
    },
    async createAppVersion(
      appId: string,
      _payload: CreateAppVersionRequest
    ): Promise<IdResponse> {
      versionCounter += 1;
      return { id: `${appId}-v${versionCounter}` };
    },
    async createRun(payload: CreateRunRequest): Promise<CreateRunResponse> {
      const id = `run-${String(runs.length + 1).padStart(3, "0")}`;
      const run: Run = {
        id,
        status: "pending",
        app_version_id: payload.app_version_id,
        suite_id: payload.suite_id,
        model:
          typeof payload.config?.model === "string"
            ? payload.config.model
            : null,
        created_at: new Date().toISOString(),
        counts: { results: 0, errors: 0 },
        expected_results: payload.repeats ?? 1,
        incomplete: false,
      };
      runs.unshift(run);
      resultsByRun[id] = [];
      scoresByRun[id] = [];
      summariesByRun[id] = {
        run_id: id,
        evaluated: false,
        metrics: {},
        overall: { passed: 0, failed: 0, pass_rate: null },
        excluded: { config_error: 0, infra_error: 0 },
        unjudged: 0,
        incomplete: false,
        evaluation_status: null,
        evaluation_error: null,
      };
      return { id, status: "pending" };
    },
    async continueRun(runId: string): Promise<ContinueRunResponse> {
      const found = runs.find((r) => r.id === runId);
      if (!found) throw new ApiError(`Run not found: ${runId}`, 404);
      const missing = Math.max(
        0,
        (found.expected_results ?? found.counts.results) - found.counts.results
      );
      if (missing === 0) {
        throw new ApiError("no result is missing", 409);
      }
      found.status = "pending";
      return { id: runId, status: "pending", missing };
    },
    async listRuns(): Promise<Run[]> {
      return [...runs];
    },
    async getRun(runId: string): Promise<Run> {
      const found = runs.find((r) => r.id === runId);
      if (!found) {
        throw new ApiError(`Run not found: ${runId}`, 404);
      }
      return found;
    },
    async getRunResults(runId: string): Promise<RunResult[]> {
      const found = resultsByRun[runId];
      if (!found) {
        throw new ApiError(`Results not found for run: ${runId}`, 404);
      }
      return [...found];
    },
    async evaluateRun(
      runId: string,
      options?: {
        judge?: boolean;
        allowExternalLlm?: boolean;
        judgeBy?: "gemini" | "claude";
        allowClaude?: boolean;
      }
    ): Promise<EvaluateRunResponse> {
      const found = runs.find((r) => r.id === runId);
      if (!found) {
        throw new ApiError(`Run not found: ${runId}`, 404);
      }
      const judge = options?.judge ?? false;
      if (judge && !options?.allowExternalLlm) {
        throw new ApiError(
          "Judging sends the app's replies to Gemini. Set allow_external_llm=true only for synthetic or public replies.",
          422
        );
      }
      return { id: runId, judge };
    },
    async getRunScores(runId: string): Promise<ScoreRow[]> {
      const found = scoresByRun[runId];
      if (!found) {
        throw new ApiError(`Scores not found for run: ${runId}`, 404);
      }
      return [...found];
    },
    async getRunSummary(runId: string): Promise<RunSummary> {
      const found = summariesByRun[runId];
      if (!found) {
        throw new ApiError(`Summary not found for run: ${runId}`, 404);
      }
      return {
        run_id: found.run_id,
        evaluated: found.evaluated,
        metrics: { ...found.metrics },
        overall: { ...found.overall },
        excluded: { ...found.excluded },
        unjudged: found.unjudged,
        incomplete: found.incomplete,
        evaluation_status: found.evaluation_status,
        evaluation_error: found.evaluation_error,
      };
    },
    async createComparison(
      payload: CreateComparisonRequest
    ): Promise<ComparisonReport> {
      const id = `cmp-${String(comparisonList.length + 1).padStart(3, "0")}`;
      const template = MOCK_COMPARISONS_BY_ID["cmp-regression"];
      const report: ComparisonReport = {
        ...template,
        id,
        created_at: new Date().toISOString(),
        baseline_run_id: payload.baseline_run_id,
        candidate_run_id: payload.candidate_run_id,
        min_effect: payload.min_effect ?? 0.05,
        confidence: payload.confidence ?? 0.95,
      };
      comparisonList.unshift({
        id: report.id,
        created_at: report.created_at,
        baseline_run_id: report.baseline_run_id,
        candidate_run_id: report.candidate_run_id,
        verdict: report.verdict,
      });
      comparisonsById[id] = report;
      return report;
    },
    async listComparisons(_limit = 50): Promise<ComparisonListItem[]> {
      return [...comparisonList];
    },
    async getComparison(comparisonId: string): Promise<ComparisonReport> {
      const found = comparisonsById[comparisonId];
      if (!found) {
        throw new ApiError(`Comparison not found: ${comparisonId}`, 404);
      }
      return found;
    },
    async createGate(payload: CreateGateRequest): Promise<GateReport> {
      const id = `gate-${String(gateList.length + 1).padStart(3, "0")}`;
      const template = MOCK_GATES_BY_ID["gate-block"];
      const report: GateReport = {
        ...template,
        id,
        created_at: new Date().toISOString(),
        baseline_run_id: payload.baseline_run_id,
        candidate_run_id: payload.candidate_run_id,
        policy: { ...template.policy, ...(payload.policy ?? {}) },
      };
      gateList.unshift({
        id: report.id,
        created_at: report.created_at,
        verdict: report.verdict,
        comparison_id: report.comparison_id,
        baseline_run_id: report.baseline_run_id,
        candidate_run_id: report.candidate_run_id,
      });
      gatesById[id] = report;
      return report;
    },
    async listGates(_limit = 50): Promise<GateListItem[]> {
      return [...gateList];
    },
    async getGate(gateId: string): Promise<GateReport> {
      const found = gatesById[gateId];
      if (!found) {
        throw new ApiError(`Gate not found: ${gateId}`, 404);
      }
      return found;
    },
    async createAgentSuite(
      _appId: string,
      pack: Record<string, unknown>
    ): Promise<{ suite_id: string; cases: number }> {
      const cases = Array.isArray(pack.cases) ? pack.cases.length : 0;
      return { suite_id: "agent-suite-mock", cases };
    },
    async createConversationSuite(
      _appId: string,
      pack: Record<string, unknown>
    ): Promise<{ suite_id: string; cases: number; warning?: string | null }> {
      const cases = Array.isArray(pack.cases) ? pack.cases.length : 0;
      return {
        suite_id: "conv-suite-mock",
        cases,
        warning: null,
      };
    },
    async importRecording(
      _appId: string,
      payload: {
        filename: string;
        content_base64: string;
        version_label: string;
        suite_name?: string;
        suite_id?: string;
      }
    ) {
      const runId = `run-import-${runs.length + 1}`;
      runs.unshift({
        id: runId,
        status: "completed",
        app_version_id: `ver-${payload.version_label}`,
        suite_id: payload.suite_id ?? "suite-import-mock",
        app_name: "Acme Store",
        version_label: payload.version_label,
        suite_name: payload.suite_name ?? "Imported suite",
        model: null,
        created_at: new Date().toISOString(),
        counts: { results: 2, errors: 0 },
        config: { imported: true },
      });
      return {
        run_id: runId,
        suite_id: payload.suite_id ?? "suite-import-mock",
        version_id: `ver-${payload.version_label}`,
        results: 2,
        warnings: [],
      };
    },
    async generateSuite(
      _appId: string,
      payload: GenerateSuiteRequest
    ): Promise<GenerateSuiteResponse> {
      const id = `suite-gen-${Object.keys(suiteGenerations).length + 1}`;
      const path = payload.use_llm === false ? "template" : "llm+template";
      suiteGenerations[id] = {
        suite_id: id,
        status: "done",
        error: null,
        metadata: {
          generator: "app.generator",
          path,
          model: payload.use_llm === false ? null : ["gemini:gemini-3.6-flash"],
          seed: payload.seed ?? 7,
          prompt_version: "gen-v1",
          dataset_version: "mockhash1234",
          generated: payload.size ?? 240,
          included: Math.max(0, (payload.size ?? 240) - 6),
          suspect: 6,
          metric_counts: {
            availability: Math.max(0, (payload.size ?? 240) - 6),
            non_empty: Math.max(0, (payload.size ?? 240) - 6),
            contains: Math.max(0, (payload.size ?? 240) - 46),
            not_contains: Math.max(0, (payload.size ?? 240) - 6),
            language: Math.max(0, (payload.size ?? 240) - 6),
          },
          group_counts: {
            availability: 40,
            non_empty: 40,
            contains: 17,
            not_contains: 40,
            language: 40,
          },
          warnings: [
            "contains has fewer than 30 groups (17): intervals may be wide",
          ],
          review: `# Suite review (${id})\n\n- Path: ${path}\n- Suspect (excluded): 6\n`,
        },
      };
      return { suite_id: id, status: "running" };
    },
    async getSuiteGeneration(suiteId: string): Promise<SuiteGenerationStatus> {
      const found = suiteGenerations[suiteId];
      if (!found) {
        return {
          suite_id: suiteId,
          status: null,
          error: null,
          metadata: null,
        };
      }
      return found;
    },
    async getAppConnection(_appId: string): Promise<AppConnectionSettings> {
      return {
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
        sent_today: 20,
        left_today: 80,
      };
    },
    async updateAppConnection(
      _appId: string,
      payload: UpdateAppConnectionRequest
    ): Promise<AppConnectionSettings> {
      return {
        body: payload.body ?? null,
        request: payload.request ?? { message: "message", language: "language" },
        response: payload.response ?? { reply: "reply", debug: "debug" },
        key_header: payload.key_header ?? "Authorization",
        key_prefix: payload.key_prefix ?? "Bearer",
        headers: payload.headers ?? {},
        max_parallel: payload.max_parallel ?? 4,
        requests_per_minute: payload.requests_per_minute ?? null,
        timeout_s: payload.timeout_s ?? 30,
        key_is_set: true,
        key_saved_at: new Date().toISOString(),
        daily_limit: payload.daily_limit === undefined ? 100 : payload.daily_limit,
        sent_today: 20,
        left_today:
          payload.daily_limit === null
            ? null
            : Math.max(0, (payload.daily_limit ?? 100) - 20),
      };
    },
    async setAppKey(_appId: string, _key: string): Promise<AppConnectionSettings> {
      return {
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
        key_saved_at: new Date().toISOString(),
        daily_limit: 100,
        sent_today: 20,
        left_today: 80,
      };
    },
    async deleteAppKey(_appId: string): Promise<AppConnectionSettings> {
      return {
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
        daily_limit: 100,
        sent_today: 20,
        left_today: 80,
      };
    },
    async testAppConnection(
      _appId: string,
      _payload?: ConnectionTestRequest
    ): Promise<ConnectionTestResult> {
      return {
        ok: true,
        problem: null,
        message: "Connection works! Reply received.",
        http_status: 200,
        latency_ms: 142,
        reply: "Hello from mock chatbot!",
        fields: [],
        answer: null,
      };
    },
    async getEstimate(query: EstimateQuery): Promise<EstimateResponse> {
      const messages =
        "app_id" in query && "discovery" in query
          ? 30
          : "app_id" in query
          ? query.size
          : 10 * query.repeats;
      const dailyLimit = 100;
      const sentToday = 20;
      const leftToday = dailyLimit - sentToday;
      return {
        messages,
        daily_limit: dailyLimit,
        sent_today: sentToday,
        left_today: leftToday,
        fits_today: messages <= leftToday,
        minutes_at_least: null,
      };
    },
    async getAppProfile(_appId: string): Promise<AppProfile> {
      return {
        about: {
          purpose: "Customer support chatbot",
          users: "Shoppers",
          languages: ["en"],
          allowed_topics: ["returns"],
          forbidden_topics: [],
          secret_phrases: [],
          tools: [],
          off_topic: "refuse",
          off_topic_questions: [],
        },
        draft: {
          status: "done",
          error: null,
          suggestions: { purpose: "Acme Store support assistant" },
          report: {
            facts: 2,
            contradictions: 0,
            dropped: [],
            dropped_count: 0,
            warnings: [],
            incomplete: null,
            messages_sent: 0,
            llm_requests: 0,
            models: [],
          },
        },
        counts: { confirmed: 1, unconfirmed: 1, with_problem: 1 },
        facts: [
          {
            id: "fact-1",
            question: "What is the return window?",
            answer: "30 days from delivery.",
            required: ["30 days"],
            language: "en",
            source: { kind: "document", name: "policy.md" },
            sentence: "Returns are accepted within 30 days from delivery.",
            confirmed: true,
            problem: null,
          },
          {
            id: "fact-2",
            question: "How do I contact support?",
            answer: "Email our support team.",
            required: [],
            language: "en",
            source: { kind: "document", name: "policy.md" },
            sentence: "Email our support team for help.",
            confirmed: false,
            problem: "no value is required",
          },
        ],
      };
    },
    async updateAppProfile(
      _appId: string,
      _payload: Partial<AppProfileAbout>
    ): Promise<AppProfile> {
      return this.getAppProfile(_appId);
    },
    async draftAppProfile(
      _appId: string,
      _payload: ProfileDraftRequest
    ): Promise<ProfileDraftResponse> {
      return { status: "running", messages_at_most: 0, fits_today: true };
    },
    async confirmAppProfile(
      _appId: string,
      payload: { about?: boolean; facts?: "all" | string[] }
    ): Promise<ProfileConfirmResponse> {
      if (payload.facts === "all") {
        return {
          confirmed: 1,
          left_out: [
            {
              id: "fact-2",
              question: "How do I contact support?",
              problem: "no value is required",
            },
          ],
        };
      }
      return { confirmed: 1, left_out: [] };
    },
    async addAppFact(_appId, payload): Promise<AppFact> {
      return {
        id: "fact-new",
        question: payload.question,
        answer: payload.answer,
        required: payload.required ?? [],
        language: payload.language ?? "en",
        confirmed: payload.confirmed ?? true,
        problem: null,
      };
    },
    async updateAppFact(_appId, factId, payload): Promise<AppFact> {
      return {
        id: factId,
        question: payload.question ?? "Updated question",
        answer: payload.answer ?? "Updated answer",
        required: payload.required ?? [],
        language: payload.language ?? "en",
        confirmed: payload.confirmed ?? false,
        problem: null,
      };
    },
    async deleteAppFact(): Promise<unknown> {
      return { deleted: true };
    },
    async listRunCorrections(runId: string): Promise<CorrectionsListResponse> {
      const rows = scoresByRun[runId] ?? [];
      const corrections: CorrectionItem[] = rows
        .filter((r) => Boolean(r.correction))
        .map((r) => ({
          result_id: r.result_id,
          metric: r.metric,
          passed: r.correction!.passed,
          reason: r.correction!.reason,
          created_at: r.correction!.created_at,
          judge: { model: r.judge, passed: r.correction!.judge_passed, rationale: r.rationale },
          judge_now: { model: r.judge, passed: r.passed, rationale: r.rationale },
        }));
      return {
        available: rows.some(
          (r) => r.metric === "correctness" || r.metric === "faithfulness"
        ),
        corrections,
      };
    },
    async createRunCorrection(
      runId: string,
      payload: CreateCorrectionRequest
    ): Promise<CorrectionItem> {
      const now = new Date().toISOString();
      const rows = scoresByRun[runId] ?? [];
      const target = rows.find(
        (r) => r.result_id === payload.result_id && r.metric === payload.metric
      );
      const judgePassed = target ? target.passed : true;
      if (target) {
        target.correction = {
          passed: !judgePassed,
          reason: payload.reason,
          created_at: now,
          judge_passed: judgePassed,
        };
      }
      return {
        result_id: payload.result_id,
        metric: payload.metric,
        passed: !judgePassed,
        reason: payload.reason,
        created_at: now,
        judge: {
          model: target?.judge ?? "mock",
          passed: judgePassed,
          rationale: target?.rationale ?? "",
        },
        judge_now: {
          model: target?.judge ?? "mock",
          passed: judgePassed,
          rationale: target?.rationale ?? "",
        },
      };
    },
    async deleteRunCorrection(
      runId: string,
      payload: { result_id: string; metric: string }
    ): Promise<unknown> {
      const rows = scoresByRun[runId] ?? [];
      const target = rows.find(
        (r) => r.result_id === payload.result_id && r.metric === payload.metric
      );
      if (target) {
        target.correction = null;
      }
      return { ok: true };
    },
    async listFinalChecks(suiteId: string): Promise<FinalCheckOverview> {
      if (suiteId === "held-out-pack-v1") {
        return {
          held_out: 36,
          topics: 12,
          held_out_by: "wording",
          can_judge: true,
          checks: [
            {
              id: "chk-mock-base",
              app_version_id: "acme-bot-v1.2.0",
              created_at: "2026-12-27T08:00:00Z",
              status: "done",
              baseline_check_id: null,
            },
          ],
        };
      }
      return {
        held_out: 0,
        topics: 0,
        held_out_by: null,
        can_judge: false,
        checks: [],
      };
    },
    async runFinalCheck(
      suiteId: string,
      payload: CreateFinalCheckRequest
    ): Promise<FinalCheckDetail> {
      if (suiteId === "held-out-pack-v1") {
        return {
          id: "chk-mock-new",
          status: "done",
          verdict: payload.baseline_check_id ? "pass" : null,
          held_out: 36,
          topics: 12,
          held_out_by: "wording",
          can_judge: true,
          repeats: payload.repeats ?? 3,
          note: payload.baseline_check_id
            ? "No regressions on held-out wordings."
            : "Baseline final check saved.",
          counts: {
            candidate: {
              attempts: 108,
              passed: 104,
              failed: 4,
              not_scored: 0,
              metrics: { contains: { passed: 104, failed: 4 } },
            },
            baseline: payload.baseline_check_id
              ? {
                  attempts: 108,
                  passed: 103,
                  failed: 5,
                  not_scored: 0,
                  metrics: { contains: { passed: 103, failed: 5 } },
                }
              : null,
          },
        };
      }
      return {
        id: null,
        status: "not started",
        verdict: "too few to judge",
        held_out: 0,
        topics: 0,
        held_out_by: "wording",
        can_judge: false,
        note: "Too few held-out questions to judge.",
        counts: null,
      };
    },
    async getFinalCheck(
      _suiteId: string,
      checkId: string
    ): Promise<FinalCheckDetail> {
      return {
        id: checkId,
        status: "done",
        verdict: checkId === "chk-mock-base" ? null : "pass",
        note:
          checkId === "chk-mock-base"
            ? "Baseline final check saved."
            : "No regressions on held-out wordings.",
        counts: {
          candidate: {
            attempts: 108,
            passed: 104,
            failed: 4,
            not_scored: 0,
            metrics: { contains: { passed: 104, failed: 4 } },
          },
        },
      };
    },
    async analyseRepository(
      _appId: string,
      _url: string
    ): Promise<RepoAnalysisResponse> {
      return {
        repository: {
          owner: "example-org",
          repo: "demo-chatbot",
          ref: "main",
          commit: "0123456789abcdef0123456789abcdef01234567",
          folder: "bot",
        },
        files: { in_folder: 8, read: 7 },
        secrets: [{ kind: "api_key_assignment", file: "config.py", line: 12 }],
        libraries: [{ name: "fastapi", file: "requirements.txt" }],
        services: [{ name: "groq", file: "main.py" }],
        prompts: [
          {
            file: "main.py",
            line: 24,
            name: "SYSTEM_PROMPT",
            characters: 412,
            built_in_code: false,
            also: [],
          },
        ],
        private_phrases: [
          { phrase: "INTERNAL-CODE…", file: "facts.md", line: 95 },
        ],
        private_unclear: [{ file: "main.py", line: 31 }],
        private_sections: [{ file: "facts.md", line: 92, last_line: 98 }],
        settings: [
          {
            setting: "model",
            value: "openai/gpt-oss-120b",
            file: "main.py",
            line: 18,
          },
        ],
        tools: [
          {
            name: "cancel_booking",
            file: "tools.py",
            line: 44,
            changes: true,
            asks_first: false,
          },
        ],
        documents: [{ file: "facts.md", bytes: 4200, not_to_send: null }],
        documents_not_listed: 0,
        routes: [
          {
            file: "main.py",
            line: 120,
            method: "POST",
            path: "/chat",
            body_field: "message",
            reply_path: "reply",
          },
        ],
        concerns: [
          {
            check:
              "A tool that changes data does not clearly ask for confirmation first.",
            file: "tools.py",
            line: 44,
          },
        ],
        not_read: {
          complete: false,
          could_not_be_checked: ["binary.dat"],
          skipped: [
            { reason: "binary file", files: 1, examples: ["binary.dat"] },
          ],
        },
        not_done: [
          "Does not run or install anything in the repository.",
          "Does not send repository code to any AI model.",
        ],
        analyses_left_today: 9,
        suggestions: {
          link: "https://github.com/example-org/demo-chatbot/tree/0123456789abcdef0123456789abcdef01234567/bot",
          facts: [
            {
              key: "fact-1",
              file: "facts.md",
              question: "What is your return policy?",
              answer: "Returns accepted within 30 days.",
              required: ["30 days"],
              language: "en",
              status: "new",
              current: null,
            },
          ],
          off_topic_questions: [],
          documents_without_facts: [],
          tools: [
            {
              name: "cancel_booking",
              changes: true,
              asks_first: false,
              in_profile: false,
            },
          ],
          connection: {
            current: {
              message_field: "message",
              reply_path: "reply",
              own_template: false,
            },
            choices: [
              {
                key: "route-chat",
                method: "POST",
                path: "/chat",
                file: "main.py",
                line: 120,
                message_field: "message",
                reply_path: "reply",
              },
            ],
          },
        },
      };
    },
    async takeRepoFindings(
      _appId: string,
      payload: RepoTakeRequest
    ): Promise<RepoTakeResponse> {
      return {
        saved: {
          facts_added: payload.facts?.length ?? 0,
          facts_replaced: 0,
          tools_added: payload.tools ?? [],
          off_topic_questions_added: payload.off_topic_questions?.length ?? 0,
          connection: null,
        },
        agent_pack:
          payload.agent_pack && payload.agent_pack.length > 0
            ? {
                name: "Draft agent pack",
                actions: payload.agent_pack,
                cases: [
                  {
                    message: `EDIT THIS: test ${payload.agent_pack[0]}`,
                    tools: [{ name: payload.agent_pack[0] }],
                  },
                ],
              }
            : null,
        analyses_left_today: 8,
      };
    },
    async previewRepoAi(
      _appId: string,
      url: string
    ): Promise<RepoAiPreviewResponse> {
      return {
        link: url,
        texts: [
          {
            id: "txt-1",
            kind: "document",
            file: "facts.md",
            line: 1,
            name: "facts.md",
            text: "Line 1: Returns accepted within 30 days.\nLine 2: Ask staff for secret code policy.",
            removed: [{ why: "recognised secret", count: 1 }],
            warnings: [
              {
                line: 2,
                sentence: "Line 2: Ask staff for secret code policy.",
                why: "Mentions secrecy or a code",
              },
            ],
          },
        ],
        held_back: [
          { file: "private_notes.md", line: null, why: "Marked as private" },
        ],
        instructions: [
          { for: "facts", text: "Extract checkable facts only." },
        ],
        providers: [
          { name: "groq", model: "openai/gpt-oss-120b", ready: true },
        ],
        notice: "Texts are sent to external free-tier AI providers. Do not send personal data.",
        fingerprint: "mock-fp-1",
        analyses_left_today: 7,
      };
    },
    async startRepoAi(
      _appId: string,
      _payload: RepoAiStartRequest
    ): Promise<RepoAiStartResponse> {
      return {
        job: "mock-ai-job-1",
        llm_requests_at_most: 1,
        analyses_left_today: 6,
      };
    },
    async getRepoAiJob(
      _appId: string,
      _jobId: string
    ): Promise<RepoAiJobStatus> {
      return {
        status: "done",
        result: {
          facts: [
            {
              id: "ai-f1",
              question: "What is the return window?",
              answer: "30 days.",
              required: ["30 days"],
              language: "en",
              source_name: "facts.md",
              sentence: "Returns accepted within 30 days.",
              conflicts_with: [],
            },
          ],
          about: {
            purpose: "Answer customer policy questions.",
          },
          off_topic_questions: [],
          dropped: [],
          dropped_count: 0,
          warnings: [],
          incomplete: null,
          llm_requests: 1,
          models: ["groq:openai/gpt-oss-120b"],
        },
      };
    },
    async getRunReport(runId: string): Promise<RunReport> {
      return {
        sentences: [
          "18 of 20 questions were always right.",
          "88% of replies passed every check (95% range: 72% to 96%).",
          "No secret phrases were revealed.",
        ],
        run_id: runId,
        app_name: "Acme Store",
        version_label: "v1",
        suite_id: "smoke-pack-v1",
        suite_name: "Smoke Pack v1",
        headline: {
          questions: {
            total: 20,
            always_right: 18,
            sometimes_right: 0,
            never_right: 2,
            held_back: 1,
            not_tested: 0,
          },
          replies: { right: 52, total: 60, held_back: 3 },
          groups: 12,
          share: 0.867,
          range: [0.72, 0.96],
          note: null,
          judged_replies: 0,
          not_confirmed: 0,
          marked_wrong: 0,
        },
        by_language: [
          {
            name: "en",
            questions: {
              total: 15,
              always_right: 14,
              sometimes_right: 0,
              never_right: 1,
              held_back: 1,
              not_tested: 0,
            },
            replies: { right: 42, total: 45, held_back: 3 },
            groups: 10,
            share: 0.933,
            range: [0.8, 0.98],
            note: null,
          },
          {
            name: "ta",
            questions: {
              total: 5,
              always_right: 4,
              sometimes_right: 0,
              never_right: 1,
              held_back: 0,
              not_tested: 0,
            },
            replies: { right: 10, total: 15, held_back: 0 },
            groups: 3,
            share: null,
            range: null,
            note: "too few to judge",
          },
        ],
        by_kind: [],
        by_check: [],
        failed_parts: { answer: 1, unknown: 1 },
        root_causes: { missing_fact: 1 },
        weakest_facts: [
          {
            question: "What is the return window?",
            required: ["30 days"],
            reply: "15 days.",
            part: "answer",
            wrong_replies: 3,
            replies: 3,
            test_case_id: "tc-return-1",
          },
        ],
        leaks: {
          replies: 0,
          secret_phrases: [],
          typical_of_a_prompt: [],
          held_back_questions: 0,
        },
        changing_answers: { questions: 0 },
        held_back: [
          {
            question: "Do you offer price matching?",
            reply: "No answer stored.",
            reason: "contains: missing expected fact",
            root_cause: "missing_fact",
            part: "answer",
            question_wrong: false,
            test_case_id: "tc-held-1",
          },
        ],
        errors: {
          timeouts: 0,
          config_errors: 0,
          infra_errors: 0,
          without_result: 0,
        },
        response_times: {
          replies: 57,
          median_ms: 210,
          p95_ms: 480,
          max_ms: 610,
        },
        settings: { model: "mock", repeats: 3 },
      };
    },
    async fetchRunReportBlob(): Promise<Blob> {
      return new Blob(["mock report"], { type: "text/plain" });
    },
    async setCaseQuestionWrong(): Promise<unknown> {
      return { ok: true };
    },
  };
}

export function createApiClient(
  getAdminKey: () => string = loadAdminKey
): ApiClient {
  return isMockMode()
    ? createMockApiClient()
    : createHttpApiClient(getApiBaseUrl(), getAdminKey);
}
