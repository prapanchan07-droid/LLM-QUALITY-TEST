export type RunStatus = "queued" | "running" | "completed" | "failed";

export interface RunCounts {
  total: number;
  completed: number;
  errors: number;
}

export interface Run {
  id: string;
  status: RunStatus;
  app_version_id: string;
  suite_id: string;
  started_at: string | null;
  finished_at: string | null;
  counts: RunCounts;
}

export interface ResultResponse {
  text: string;
  debug: Record<string, unknown>;
}

export interface RunResult {
  id: string;
  test_case_id: string;
  repeat_index: number;
  response: ResultResponse;
  latency_ms: number;
  error: string | null;
}

export interface AppRecord {
  id: string;
  name: string;
  endpoint_url?: string;
  auth_env_var?: string;
}

export interface CreateAppRequest {
  name: string;
  endpoint_url?: string;
  auth_env_var?: string;
}

export interface AppVersionRecord {
  id: string;
  app_id: string;
  label: string;
  metadata?: Record<string, unknown>;
}

export interface CreateAppVersionRequest {
  label: string;
  metadata?: Record<string, unknown>;
}

export interface CreateRunRequest {
  app_version_id: string;
  suite_id: string;
  repeats?: number;
}

export interface ApiClient {
  createApp(payload: CreateAppRequest): Promise<AppRecord>;
  createAppVersion(
    appId: string,
    payload: CreateAppVersionRequest
  ): Promise<AppVersionRecord>;
  createRun(payload: CreateRunRequest): Promise<Run>;
  listRuns(): Promise<Run[]>;
  getRun(runId: string): Promise<Run>;
  getRunResults(runId: string): Promise<RunResult[]>;
}
