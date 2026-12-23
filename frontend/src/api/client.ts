import {
  MOCK_APPS,
  MOCK_RESULTS_BY_RUN,
  MOCK_RUNS,
  MOCK_SCORES_BY_RUN,
  MOCK_SUMMARIES_BY_RUN,
  MOCK_VERSIONS,
} from "../mocks/data";
import {
  ApiClient,
  AppRecord,
  AppVersionRecord,
  CreateAppRequest,
  CreateAppVersionRequest,
  CreateRunRequest,
  EvaluateRunResponse,
  Run,
  RunResult,
  RunSummary,
  ScoreRow,
} from "./types";

const DEFAULT_API_URL = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_URL;
  return (configured && configured.trim()) || DEFAULT_API_URL;
}

export function isMockMode(): boolean {
  return String(import.meta.env.VITE_USE_MOCK).toLowerCase() === "true";
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(
  baseUrl: string,
  path: string,
  init?: RequestInit
): Promise<T> {
  const url = `${baseUrl.replace(/\/$/, "")}${path}`;
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const data = await response.json();
      if (data && typeof data.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // Keep default status message.
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

export function createHttpApiClient(
  baseUrl: string = getApiBaseUrl()
): ApiClient {
  return {
    createApp(payload: CreateAppRequest): Promise<AppRecord> {
      return requestJson<AppRecord>(baseUrl, "/apps", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    createAppVersion(
      appId: string,
      payload: CreateAppVersionRequest
    ): Promise<AppVersionRecord> {
      return requestJson<AppVersionRecord>(
        baseUrl,
        `/apps/${encodeURIComponent(appId)}/versions`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );
    },
    createRun(payload: CreateRunRequest): Promise<Run> {
      return requestJson<Run>(baseUrl, "/runs", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    listRuns(): Promise<Run[]> {
      return requestJson<Run[]>(baseUrl, "/runs");
    },
    getRun(runId: string): Promise<Run> {
      return requestJson<Run>(baseUrl, `/runs/${encodeURIComponent(runId)}`);
    },
    getRunResults(runId: string): Promise<RunResult[]> {
      return requestJson<RunResult[]>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/results`
      );
    },
    async evaluateRun(runId: string): Promise<EvaluateRunResponse> {
      const url = `${baseUrl.replace(/\/$/, "")}/runs/${encodeURIComponent(
        runId
      )}/evaluate`;
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      if (!response.ok) {
        let detail = `Request failed with status ${response.status}`;
        try {
          const data = await response.json();
          if (data && typeof data.detail === "string") {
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
          if (data && typeof data.status === "string") {
            return { status: data.status, run_id: data.run_id ?? runId };
          }
        } catch {
          // Empty 202 body is valid.
        }
        return { status: "accepted", run_id: runId };
      }
      return (await response.json()) as EvaluateRunResponse;
    },
    getRunScores(runId: string): Promise<ScoreRow[]> {
      return requestJson<ScoreRow[]>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/scores`
      );
    },
    getRunSummary(runId: string): Promise<RunSummary> {
      return requestJson<RunSummary>(
        baseUrl,
        `/runs/${encodeURIComponent(runId)}/summary`
      );
    },
  };
}

export function createMockApiClient(): ApiClient {
  const apps: AppRecord[] = [...MOCK_APPS];
  const versions: AppVersionRecord[] = [...MOCK_VERSIONS];
  const runs: Run[] = [...MOCK_RUNS];
  const resultsByRun: Record<string, RunResult[]> = { ...MOCK_RESULTS_BY_RUN };
  const scoresByRun: Record<string, ScoreRow[]> = { ...MOCK_SCORES_BY_RUN };
  const summariesByRun: Record<string, RunSummary> = {
    ...MOCK_SUMMARIES_BY_RUN,
  };

  return {
    async createApp(payload: CreateAppRequest): Promise<AppRecord> {
      const record: AppRecord = {
        id: `app-${apps.length + 1}`,
        ...payload,
      };
      apps.push(record);
      return record;
    },
    async createAppVersion(
      appId: string,
      payload: CreateAppVersionRequest
    ): Promise<AppVersionRecord> {
      const record: AppVersionRecord = {
        id: `${appId}-${payload.label}`,
        app_id: appId,
        label: payload.label,
        metadata: payload.metadata,
      };
      versions.push(record);
      return record;
    },
    async createRun(payload: CreateRunRequest): Promise<Run> {
      const run: Run = {
        id: `run-${String(runs.length + 1).padStart(3, "0")}`,
        status: "queued",
        app_version_id: payload.app_version_id,
        suite_id: payload.suite_id,
        started_at: null,
        finished_at: null,
        counts: { total: 0, completed: 0, errors: 0 },
      };
      runs.unshift(run);
      resultsByRun[run.id] = [];
      scoresByRun[run.id] = [];
      summariesByRun[run.id] = {
        metrics: {},
        excluded: { config_error: 0, infra_error: 0 },
        overall_pass_rate: 0,
      };
      return run;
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
    async evaluateRun(runId: string): Promise<EvaluateRunResponse> {
      const found = runs.find((r) => r.id === runId);
      if (!found) {
        throw new ApiError(`Run not found: ${runId}`, 404);
      }
      return { status: "accepted", run_id: runId };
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
        metrics: { ...found.metrics },
        excluded: { ...found.excluded },
        overall_pass_rate: found.overall_pass_rate,
      };
    },
  };
}

export function createApiClient(): ApiClient {
  return isMockMode() ? createMockApiClient() : createHttpApiClient();
}
