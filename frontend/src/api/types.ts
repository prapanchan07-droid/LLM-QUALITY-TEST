export type RunStatus = "pending" | "running" | "completed" | "failed";

export type ComparisonVerdict =
  | "regression"
  | "improvement"
  | "no_change"
  | "inconclusive";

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
  incomplete?: boolean;
  evaluation_status?: "running" | "done" | "failed" | null;
  evaluation_error?: string | null;
}

export interface ComparisonListItem {
  id: string;
  created_at: string;
  baseline_run_id: string;
  candidate_run_id: string;
  verdict: ComparisonVerdict;
}

export interface CreateComparisonRequest {
  baseline_run_id: string;
  candidate_run_id: string;
  min_effect?: number;
  confidence?: number;
}

export interface MetricSideStats {
  passed: number;
  total: number;
  pass_rate: number;
  ci: [number, number];
}

export interface ComparisonCaseRow {
  test_case_id: string;
  baseline_pass_fraction: number;
  candidate_pass_fraction: number;
  flaky_in: string[];
}

export interface ComparisonMetric {
  verdict: ComparisonVerdict;
  cases_scored: number;
  attempts: { baseline?: number; candidate?: number };
  baseline: MetricSideStats | null;
  candidate: MetricSideStats | null;
  delta: number | null;
  delta_ci: [number, number] | null;
  z_interval: [number, number] | null;
  delta_including_flaky: number | null;
  flaky_cases: string[];
  note: string | null;
  cases: ComparisonCaseRow[];
}

export interface LatencyStat {
  baseline_ms: number;
  candidate_ms: number;
  delta_ms: number;
  delta_ci_ms: [number, number];
}

export interface LatencyComparison {
  cases: number;
  median: LatencyStat;
  p95: LatencyStat;
}

export interface ComparisonReport {
  id: string;
  created_at: string;
  baseline_run_id: string;
  candidate_run_id: string;
  verdict: ComparisonVerdict;
  min_effect: number;
  confidence: number;
  cases_compared: number;
  excluded: {
    baseline: ExcludedCounts;
    candidate: ExcludedCounts;
  };
  unjudged: {
    baseline: number;
    candidate: number;
  };
  judges: {
    baseline: string[];
    candidate: string[];
  };
  warnings: string[];
  metrics: Record<string, ComparisonMetric>;
  latency_ms: LatencyComparison | null;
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
  createComparison(payload: CreateComparisonRequest): Promise<ComparisonReport>;
  listComparisons(limit?: number): Promise<ComparisonListItem[]>;
  getComparison(comparisonId: string): Promise<ComparisonReport>;
}
