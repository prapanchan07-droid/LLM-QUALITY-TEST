export type RunStatus = "pending" | "running" | "completed" | "failed";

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
  results: number;
  errors: number;
}

export interface Run {
  id: string;
  status: RunStatus;
  app_version_id: string;
  suite_id: string;
  model: string | null;
  created_at: string;
  counts: RunCounts;
}

export interface ResultResponse {
  text: string;
  raw?: unknown;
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
  pass_rate: number | null;
}

export interface ExcludedCounts {
  config_error: number;
  infra_error: number;
}

export interface RunSummary {
  run_id: string;
  evaluated: boolean;
  metrics: Record<string, MetricSummary>;
  overall: MetricSummary;
  excluded: ExcludedCounts;
  unjudged: number;
}

export interface IdResponse {
  id: string;
}

export interface CreateRunResponse {
  id: string;
  status: RunStatus;
}

export interface EvaluateRunResponse {
  id: string;
  judge: boolean;
}

export interface CreateAppRequest {
  name: string;
  endpoint_url: string;
  auth_env_var: string;
  profile?: Record<string, unknown>;
}

export interface CreateAppVersionRequest {
  label: string;
  notes?: string | null;
}

export interface CreateRunRequest {
  app_version_id: string;
  suite_id: string;
  repeats?: number;
  seed?: number | null;
  temperature?: number | null;
  config?: Record<string, unknown>;
}

export interface ApiClient {
  createApp(payload: CreateAppRequest): Promise<IdResponse>;
  createAppVersion(
    appId: string,
    payload: CreateAppVersionRequest
  ): Promise<IdResponse>;
  createRun(payload: CreateRunRequest): Promise<CreateRunResponse>;
  listRuns(): Promise<Run[]>;
  getRun(runId: string): Promise<Run>;
  getRunResults(runId: string): Promise<RunResult[]>;
  evaluateRun(
    runId: string,
    options?: { judge?: boolean }
  ): Promise<EvaluateRunResponse>;
  getRunScores(runId: string): Promise<ScoreRow[]>;
  getRunSummary(runId: string): Promise<RunSummary>;
}
