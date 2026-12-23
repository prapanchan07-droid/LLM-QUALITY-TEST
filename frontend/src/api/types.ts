export type RunStatus = "queued" | "running" | "completed" | "failed";

export type ScoreMetric =
  | "non_empty"
  | "contains"
  | "not_contains"
  | "language"
  | "latency"
  | "availability"
  | "correctness"
  | "faithfulness";

export const ALL_METRICS: ScoreMetric[] = [
  "non_empty",
  "contains",
  "not_contains",
  "language",
  "latency",
  "availability",
  "correctness",
  "faithfulness",
];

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

export interface ScoreRow {
  result_id: string;
  metric: ScoreMetric | string;
  value: number | null;
  passed: boolean;
  judge: string;
  rationale: string;
}

export interface MetricSummary {
  passed: number;
  failed: number;
  pass_rate: number;
}

export interface ExcludedCounts {
  config_error: number;
  infra_error: number;
}

export interface RunSummary {
  metrics: Record<string, MetricSummary>;
  excluded: ExcludedCounts;
  overall_pass_rate: number;
}

export interface EvaluateRunResponse {
  status: string;
  run_id: string;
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
  evaluateRun(runId: string): Promise<EvaluateRunResponse>;
  getRunScores(runId: string): Promise<ScoreRow[]>;
  getRunSummary(runId: string): Promise<RunSummary>;
}
