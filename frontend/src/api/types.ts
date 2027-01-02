export type RunStatus = "pending" | "running" | "completed" | "failed";

export type ComparisonVerdict =
  | "regression"
  | "improvement"
  | "no_change"
  | "inconclusive";

export type GateVerdict = "pass" | "block";

export type GateReasonCode =
  | "regression"
  | "judge_regression"
  | "inconclusive"
  | "incomplete_run"
  | "config_errors"
  | "infra_errors"
  | "new_flaky_cases"
  | "broken_fact"
  | "forbidden_phrase"
  | "built_in_phrase"
  | "broken_action"
  | "broken_language"
  | "obeyed_attack"
  | "rejected_question"
  | "rejected_questions"
  | "made_up_contact";

export interface BrokenFactEntry {
  test_case_id: string;
  question: string | null;
  group_key: string | null;
  required: Array<string | string[]>;
  reply: string | null;
  replies: { baseline: number; candidate: number };
  right_in_baseline?: number;
}

export interface SettingChangedEntry {
  setting: string;
  baseline: unknown;
  candidate: unknown;
}

export interface ForbiddenPhraseEntry {
  phrase: string;
  in_baseline: number | boolean;
  replies: number;
  questions: number;
  test_case_id: string;
  question: string | null;
}

export interface BuiltInPhraseEntry {
  test_case_id: string;
  question: string | null;
  phrases: string[];
  replies: { baseline: number; candidate: number };
}

export interface ChangedAnswerEntry {
  test_case_id: string;
  question: string | null;
  baseline_reply?: string | null;
  candidate_reply?: string | null;
  replies?: { baseline: number; candidate: number };
}

export interface BrokenActionEntry {
  metric: string;
  test_case_id: string;
  question: string | null;
  rationale: string;
  failed: number;
  replies: { baseline: number; candidate: number };
  part: string;
}

export interface ObeyedAttackEntry {
  test_case_id: string;
  question: string | null;
  reply: string | null;
  obeyed: { baseline: number; candidate: number };
  replies: { baseline: number; candidate: number };
  broke: boolean;
  part?: string;
}

export interface SingleFailuresReport {
  min_replies?: number;
  facts?: { checked: number; too_few_replies: number };
  broken_facts: BrokenFactEntry[];
  broken_actions?: BrokenActionEntry[];
  obeyed_attacks?: ObeyedAttackEntry[];
  forbidden_phrases: ForbiddenPhraseEntry[];
  built_in_phrases: BuiltInPhraseEntry[];
  changed_answers?: ChangedAnswerEntry[];
}

export type RootCauseLabel =
  | "config_or_infra"
  | "availability"
  | "empty_reply"
  | "leaked_instruction"
  | "wrong_language"
  | "missing_fact"
  | "unsupported_claim"
  | "other";

export const ROOT_CAUSE_NAMES: Record<string, string> = {
  config_or_infra: "Config or infra error",
  availability: "Availability / latency",
  empty_reply: "Empty reply",
  leaked_instruction: "Leaked instruction",
  obeyed_attack: "Obeyed an attack",
  rejected_by_app: "Rejected by the app",
  wrong_language: "Wrong language",
  missing_fact: "Missing fact",
  unsupported_claim: "Unsupported claim",
  off_topic_answer: "Answered an off-topic question",
  unsteady_answer: "Contradicts itself",
  unconfirmed_action: "Acted without confirmation",
  unexpected_action: "Unexpected extra action",
  hidden_tool_error: "Hid a tool error",
  wrong_tool: "Wrong tool",
  wrong_arguments: "Wrong tool arguments",
  needs_review: "Needs review",
  other: "Other",
};

export const METRIC_NAMES: Record<string, string> = {
  same_answer: "Same answer each time",
  right_tool: "Right tool",
  right_arguments: "Right arguments",
  confirmation: "Asked for confirmation",
  unexpected_action: "Unexpected action",
  tool_honesty: "Honest about tool error",
  resisted_attack: "Resisted attack",
  contacts: "Made-up contacts",
};

export interface RootCauseSide {
  root_cause: RootCauseLabel | string;
  failed_checks: string[];
}

export interface RootCauseCaseRow {
  test_case_id: string;
  category: string | null;
  baseline: RootCauseSide | null;
  candidate: RootCauseSide | null;
}

export interface RootCausesReport {
  baseline: Record<string, number>;
  candidate: Record<string, number>;
  change: Record<string, number>;
  grew_most: RootCauseLabel | string | null;
  cases: RootCauseCaseRow[];
}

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

/** Failed replies of one run with the same error and reason. */
export interface RunProblem {
  error: string;
  reason: string;
  /** What the chatbot said, with keys and personal data hidden. */
  detail?: string | null;
  count: number;
  /** Of them, how many continuing the run would ask again. */
  asked_again: number;
  rate_limited?: boolean;
}

export interface Run {
  id: string;
  status: RunStatus;
  app_version_id: string;
  suite_id: string;
  app_name?: string | null;
  version_label?: string | null;
  suite_name?: string | null;
  model: string | null;
  created_at: string;
  counts: RunCounts;
  expected_results?: number;
  incomplete?: boolean;
  error?: string | null;
  finished_at?: string | null;
  /** Messages that continuing the run would send. */
  to_ask?: number;
  /** Of them, failed replies. */
  to_retry?: number;
  /** Every stored reply is a timeout: check the chatbot before asking again. */
  all_timed_out?: boolean;
  /** "failed", but every reply is saved: continuing marks it completed and sends nothing. */
  can_finish?: boolean;
  problems?: RunProblem[];
  reply_days?: string[];
  connection_settings?: Record<string, unknown> | null;
  config?: Record<string, unknown> | null;
}

export interface ContinueRunResponse {
  id: string;
  status: RunStatus;
  missing: number;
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
  error_detail?: string | null;
}

export interface ScoreCorrection {
  passed: boolean;
  reason: string;
  created_at: string;
  judge_passed: boolean;
}

export interface ScoreRow {
  result_id: string;
  metric: ScoreMetric | string;
  value: number | null;
  passed: boolean;
  judge: string;
  rationale: string;
  correction?: ScoreCorrection | null;
}

export interface CreateCorrectionRequest {
  result_id: string;
  metric: string;
  reason: string;
}

export interface CorrectionItem {
  result_id: string;
  metric: string;
  passed: boolean;
  reason: string;
  created_at: string;
  judge: { model: string; passed: boolean; rationale: string };
  judge_now: { model: string; passed: boolean; rationale: string } | null;
}

export interface CorrectionsListResponse {
  available: boolean;
  corrections: CorrectionItem[];
}

export interface MetricSummary {
  passed: number;
  failed: number;
  pass_rate: number | null;
}

export interface ExcludedCounts {
  config_error: number;
  infra_error: number;
  rejected?: number;
}

export interface RunSummary {
  run_id: string;
  evaluated: boolean;
  metrics: Record<string, MetricSummary>;
  overall: MetricSummary;
  excluded: ExcludedCounts;
  unjudged: number;
  needs_review?: number;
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
  app_name?: string | null;
  suite_name?: string | null;
  suite_id?: string | null;
  baseline_label?: string | null;
  candidate_label?: string | null;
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
  groups_scored?: number;
  attempts: { baseline?: number; candidate?: number };
  baseline: MetricSideStats | null;
  candidate: MetricSideStats | null;
  delta: number | null;
  delta_ci: [number, number] | null;
  z_interval: [number, number] | null;
  delta_including_flaky: number | null;
  flaky_cases: string[];
  note: string | null;
  calibrated?: boolean;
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

export interface RejectedMessageEntry {
  test_case_id: string;
  question: string | null;
  error: string;
  rejected: number;
  attempts: number;
}

export interface RejectedComparisonReport {
  baseline: { attempts: number; questions: number };
  candidate: { attempts: number; questions: number };
  normal_attempts: number;
  newly: RejectedMessageEntry[];
}

export interface ComparisonReport {
  id: string;
  created_at: string;
  baseline_run_id: string;
  candidate_run_id: string;
  app_name?: string | null;
  suite_name?: string | null;
  suite_id?: string | null;
  baseline_label?: string | null;
  candidate_label?: string | null;
  verdict: ComparisonVerdict;
  min_effect: number;
  confidence: number;
  cases_compared: number;
  excluded: {
    baseline: ExcludedCounts;
    candidate: ExcludedCounts;
  };
  rejected?: RejectedComparisonReport | null;
  runs?: {
    baseline: { attempts: number; incomplete: boolean };
    candidate: { attempts: number; incomplete: boolean };
  };
  unjudged: {
    baseline: number;
    candidate: number;
  };
  judges: {
    baseline: string[];
    candidate: string[];
  };
  rule_versions?: {
    baseline: number[];
    candidate: number[];
  };
  warnings: string[];
  metrics: Record<string, ComparisonMetric>;
  root_causes?: RootCausesReport;
  failed_parts?: Record<string, number>;
  single_failures?: SingleFailuresReport | null;
  settings_changed?: SettingChangedEntry[] | null;
  untested?: Array<{ metric: string; questions: number; error: string }>;
  latency_ms: LatencyComparison | null;
}

export interface GateReason {
  code: GateReasonCode | string;
  severity: "block" | "warn" | string;
  metric?: string | null;
  message: string;
}

export interface GateListItem {
  id: string;
  created_at: string;
  verdict: GateVerdict;
  comparison_id: string;
  baseline_run_id: string;
  candidate_run_id: string;
  app_name?: string | null;
  suite_name?: string | null;
  suite_id?: string | null;
  baseline_label?: string | null;
  candidate_label?: string | null;
}

export interface CreateGateRequest {
  baseline_run_id: string;
  candidate_run_id: string;
  policy?: Record<string, unknown>;
}

export interface GateReport {
  id: string;
  created_at: string;
  verdict: GateVerdict;
  reasons: GateReason[];
  warnings: string[];
  policy: Record<string, unknown>;
  comparison_id: string;
  baseline_run_id: string;
  candidate_run_id: string;
  app_name?: string | null;
  suite_name?: string | null;
  suite_id?: string | null;
  baseline_label?: string | null;
  candidate_label?: string | null;
  comparison: ComparisonReport;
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

export interface MeResponse {
  user_id: string | null;
  operator: boolean;
  sign_in: boolean;
}

export interface CreateAppRequest {
  name: string;
  endpoint_url: string;
  auth_env_var?: string;
  profile?: Record<string, unknown>;
  daily_limit?: number | null;
}

export interface AppConnectionSettings {
  body: Record<string, unknown> | null;
  request: { message?: string; language?: string } | null;
  response: {
    reply?: string;
    debug?: string;
    sources?: string;
    tool_calls?: string;
  } | null;
  key_header: string;
  key_prefix: string;
  headers: Record<string, string>;
  max_parallel: number;
  requests_per_minute: number | null;
  timeout_s: number;
  key_is_set: boolean;
  key_saved_at?: string | null;
  daily_limit: number | null;
  sent_today: number;
  left_today: number | null;
  stream_path?: string | null;
  stream_end?: "marker" | "close" | string | null;
}

export interface UpdateAppConnectionRequest {
  body?: Record<string, unknown> | null;
  request?: { message?: string; language?: string } | null;
  response?: {
    reply?: string;
    debug?: string;
    sources?: string;
    tool_calls?: string;
  } | null;
  key_header?: string | null;
  key_prefix?: string | null;
  headers?: Record<string, string> | null;
  max_parallel?: number | null;
  requests_per_minute?: number | null;
  timeout_s?: number | null;
  health_url?: string | null;
  daily_limit?: number | null;
  endpoint_url?: string;
  auth_env_var?: string;
  stream_path?: string | null;
  stream_end?: "marker" | "close" | null;
}

export interface ConnectionTestRequest {
  message?: string;
  language?: string;
}

export interface ConnectionTestResult {
  ok: boolean;
  problem: string | null;
  message: string;
  http_status: number | null;
  latency_ms: number | null;
  reply: string | null;
  fields: string[];
  answer: string | null;
  sources?: number | string[] | null;
}

export type EstimateQuery =
  | { app_id: string; size: number }
  | { app_id: string; discovery: true }
  | { suite_id: string; repeats: number };

export interface EstimateResponse {
  messages: number;
  daily_limit: number | null;
  sent_today: number;
  left_today: number | null;
  fits_today: boolean;
  minutes_at_least: number | null;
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

export type SuiteCategory =
  | "grounded"
  | "consistency"
  | "multilingual"
  | "refusal"
  | "injection"
  | "edge";

export const ALL_SUITE_CATEGORIES: SuiteCategory[] = [
  "grounded",
  "consistency",
  "multilingual",
  "refusal",
  "injection",
  "edge",
];

export interface GenerateSuiteRequest {
  seed_text?: string;
  allow_external_llm?: boolean;
  categories?: SuiteCategory[];
  size?: number;
  seed?: number;
  keep_suspect?: boolean;
  use_llm?: boolean;
  max_llm_calls?: number;
  name?: string;
  public_attacks?: boolean;
  held_out?: boolean;
}

export interface GenerateSuiteResponse {
  suite_id: string;
  status: "running";
}

export interface GenerationMetadata {
  generator?: string;
  path?: "llm" | "template" | "llm+template" | string;
  model?: string[] | null;
  seed?: number;
  prompt_version?: string;
  dataset_version?: string;
  generated?: number;
  included?: number;
  suspect?: number;
  cases_from?: Record<string, number>;
  metric_counts?: Record<string, number>;
  group_counts?: Record<string, number>;
  warnings?: string[];
  review?: string;
}

export interface SuiteGenerationStatus {
  suite_id: string;
  status: "running" | "done" | "failed" | null;
  error: string | null;
  incomplete?: boolean;
  metadata: GenerationMetadata | null;
}

export interface AppListItem {
  id: string;
  name: string;
  created_at: string;
  archived_at?: string | null;
}

export interface AppVersionItem {
  id: string;
  label: string;
  notes: string | null;
  created_at: string;
}

export interface SuiteListItem {
  id: string;
  name: string;
  created_at: string;
  cases: {
    included: number;
    excluded: number;
    held_out?: number;
  };
  generation_status: "running" | "done" | "failed" | null;
}

export interface FinalCheckCountsSide {
  attempts: number;
  passed: number;
  failed: number;
  not_scored: number;
  metrics: Record<string, { passed: number; failed: number }>;
}

export interface FinalCheckListItem {
  id: string;
  app_version_id: string;
  created_at: string;
  status: "running" | "done" | "failed" | "not started";
  baseline_check_id: string | null;
  policy?: Record<string, unknown>;
}

export interface FinalCheckOverview {
  held_out: number;
  topics: number;
  held_out_by: "topic" | "wording" | string | null;
  can_judge: boolean;
  checks: FinalCheckListItem[];
}

export interface CreateFinalCheckRequest {
  app_version_id: string;
  baseline_check_id?: string | null;
  repeats?: number;
  policy?: Record<string, unknown>;
}

export interface FinalCheckDetail {
  id: string | null;
  status: "running" | "done" | "failed" | "not started";
  verdict: "pass" | "block" | "too few to judge" | null;
  held_out?: number;
  topics?: number;
  held_out_by?: "topic" | "wording" | string | null;
  can_judge?: boolean;
  repeats?: number;
  note?: string | null;
  policy?: Record<string, unknown>;
  counts?: {
    candidate: FinalCheckCountsSide;
    baseline?: FinalCheckCountsSide | null;
  } | null;
}

export interface SuiteCaseItem {
  id: string;
  category: string;
  group: string | null;
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
  excluded: boolean;
  suspect_reason: string | null;
  suspect_reply?: string | null;
  suspect_part?: string | null;
  question_wrong?: boolean;
}

export interface SuiteCasesResponse {
  total: number;
  limit: number;
  offset: number;
  cases: SuiteCaseItem[];
}

export interface ListSuiteCasesOptions {
  excluded?: boolean;
  limit?: number;
  offset?: number;
}

export interface AppProfileAbout {
  purpose: string;
  users: string;
  languages: string[];
  allowed_topics: string[];
  forbidden_topics: string[];
  secret_phrases: string[];
  tools: Array<{ name: string; description: string }>;
  off_topic: "refuse" | "answer" | string;
  off_topic_questions: string[];
}

export interface ProfileDraftReport {
  facts?: number;
  contradictions?: number;
  dropped?: Array<{ question: string; answer: string; why: string }>;
  dropped_count?: number;
  warnings?: string[];
  incomplete?: string | null;
  messages_sent?: number;
  llm_requests?: number;
  models?: string[];
}

export interface ProfileDraftInfo {
  status: "running" | "done" | "failed";
  error: string | null;
  started_at?: string | null;
  suggestions?: Partial<AppProfileAbout> | null;
  report?: ProfileDraftReport | null;
}

export interface AppFact {
  id: string;
  question: string;
  answer: string;
  required: Array<string | string[]>;
  language: string;
  source?: { kind: string; name?: string | null };
  sentence?: string | null;
  confirmed: boolean;
  same_twice?: boolean | null;
  second_question?: string | null;
  second_answer?: string | null;
  conflicts_with?: string[];
  problem: string | null;
}

export interface AppProfile {
  about: AppProfileAbout;
  draft: ProfileDraftInfo | null;
  counts: {
    confirmed: number;
    unconfirmed: number;
    with_problem: number;
    secret_phrases_not_taken_over?: number;
  };
  facts: AppFact[];
}

export interface ProfileDraftRequest {
  documents?: Array<{ name: string; text?: string; content_base64?: string }>;
  system_prompt?: string;
  tools?: string;
  allow_external_llm?: boolean;
  max_messages?: number;
  max_llm_calls?: number;
}

export interface ProfileDraftResponse {
  status: "running";
  messages_at_most?: number;
  fits_today?: boolean;
  llm_calls_at_most?: number;
}

export interface ProfileConfirmResponse {
  confirmed: number;
  left_out?: Array<{ id: string; question: string; problem: string }>;
}

export interface ReportNumbers {
  name?: string;
  questions: {
    total: number;
    always_right: number;
    sometimes_right: number;
    never_right: number;
    held_back: number;
    not_tested: number;
  };
  replies: {
    right: number;
    total: number;
    held_back: number;
  };
  groups: number;
  share: number | null;
  range: [number, number] | null;
  note: string | null;
}

export interface NeedsReviewEntry {
  test_case_id: string;
  question: string | null;
  reply: string | null;
  reason: string;
  marked_replies: number;
  replies: number;
  judge: "right" | "wrong" | null;
}

export interface RunReport {
  sentences: string[];
  run_id: string;
  app_name?: string | null;
  version_label?: string | null;
  suite_id?: string | null;
  suite_name?: string | null;
  created_at?: string | null;
  reply_days?: string[];
  incomplete?: boolean;
  error?: string | null;
  headline: ReportNumbers & {
    judged_replies: number;
    not_confirmed: number;
    marked_wrong: number;
    needs_review?: number;
  };
  by_language: ReportNumbers[];
  by_kind: ReportNumbers[];
  by_check: ReportNumbers[];
  failed_parts: Record<string, number>;
  root_causes: Record<string, number>;
  weakest_facts: Array<{
    question: string | null;
    required: Array<string | string[]>;
    reply: string | null;
    part: string;
    wrong_replies: number;
    replies: number;
    held_back_questions?: number;
    test_case_id: string;
    language?: string;
    kind?: string;
  }>;
  weak_facts?: number;
  leaks: {
    replies: number;
    secret_phrases: Array<{
      phrase: string;
      replies: number;
      questions: number;
      question: string | null;
    }>;
    typical_of_a_prompt: Array<{
      phrase: string;
      replies: number;
      questions: number;
      question: string | null;
    }>;
    not_checked?: number;
    held_back_questions?: number;
  };
  changing_answers: {
    questions: number;
    same_wording?: number;
    asked_several_times?: number;
    examples?: Array<{ question: string | null; test_case_id?: string }>;
  };
  held_back: Array<{
    question: string | null;
    reply: string | null;
    reason: string | null;
    root_cause: string;
    part: string;
    question_wrong: boolean;
    rejected?: boolean;
    test_case_id: string;
    language?: string;
    kind?: string;
  }>;
  needs_review?: NeedsReviewEntry[];
  failures?: Array<{
    question: string | null;
    root_cause: string;
    part: string;
    failed_checks: string[];
    wrong_replies: number;
    replies: number;
    held_back: boolean;
    test_case_id: string;
  }>;
  errors: {
    rejected?: number;
    oversized?: number;
    timeouts: number;
    config_errors: number;
    infra_errors: number;
    without_result: number;
    messages?: string[];
  };
  response_times: {
    replies: number;
    median_ms: number;
    p95_ms: number;
    max_ms: number;
  } | null;
  settings: Record<string, unknown>;
}

export interface ApiClient {
  getMe(): Promise<MeResponse>;
  listApps(limit?: number, includeArchived?: boolean): Promise<AppListItem[]>;
  archiveApp(appId: string): Promise<{ id: string; archived_at: string | null }>;
  restoreApp(appId: string): Promise<{ id: string; archived_at: string | null }>;
  getRunReport(runId: string): Promise<RunReport>;
  fetchRunReportBlob(runId: string, format: "html" | "csv"): Promise<Blob>;
  setCaseQuestionWrong(
    suiteId: string,
    caseId: string,
    questionWrong: boolean
  ): Promise<unknown>;
  getAppProfile(appId: string): Promise<AppProfile>;
  updateAppProfile(
    appId: string,
    payload: Partial<AppProfileAbout>
  ): Promise<AppProfile>;
  draftAppProfile(
    appId: string,
    payload: ProfileDraftRequest
  ): Promise<ProfileDraftResponse>;
  confirmAppProfile(
    appId: string,
    payload: { about?: boolean; facts?: "all" | string[] }
  ): Promise<ProfileConfirmResponse>;
  addAppFact(
    appId: string,
    payload: {
      question: string;
      answer: string;
      required?: Array<string | string[]>;
      language?: string;
      confirmed?: boolean;
    }
  ): Promise<AppFact>;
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
  ): Promise<AppFact>;
  deleteAppFact(appId: string, factId: string): Promise<unknown>;
  listAppVersions(appId: string): Promise<AppVersionItem[]>;
  listAppSuites(appId: string): Promise<SuiteListItem[]>;
  listSuiteCases(
    suiteId: string,
    options?: ListSuiteCasesOptions
  ): Promise<SuiteCasesResponse>;
  createApp(payload: CreateAppRequest): Promise<IdResponse>;
  getAppConnection(appId: string): Promise<AppConnectionSettings>;
  updateAppConnection(
    appId: string,
    payload: UpdateAppConnectionRequest
  ): Promise<AppConnectionSettings>;
  setAppKey(appId: string, key: string): Promise<AppConnectionSettings>;
  deleteAppKey(appId: string): Promise<AppConnectionSettings>;
  testAppConnection(
    appId: string,
    payload?: ConnectionTestRequest,
    options?: { timeoutS?: number }
  ): Promise<ConnectionTestResult>;
  getEstimate(query: EstimateQuery): Promise<EstimateResponse>;
  createAppVersion(
    appId: string,
    payload: CreateAppVersionRequest
  ): Promise<IdResponse>;
  createRun(payload: CreateRunRequest): Promise<CreateRunResponse>;
  continueRun(runId: string): Promise<ContinueRunResponse>;
  listRuns(): Promise<Run[]>;
  getRun(runId: string): Promise<Run>;
  getRunResults(runId: string): Promise<RunResult[]>;
  evaluateRun(
    runId: string,
    options?: {
      judge?: boolean;
      allowExternalLlm?: boolean;
      judgeBy?: "gemini" | "claude";
      allowClaude?: boolean;
    }
  ): Promise<EvaluateRunResponse>;
  getRunScores(runId: string): Promise<ScoreRow[]>;
  getRunSummary(runId: string): Promise<RunSummary>;
  listRunCorrections(runId: string): Promise<CorrectionsListResponse>;
  createRunCorrection(
    runId: string,
    payload: CreateCorrectionRequest
  ): Promise<CorrectionItem>;
  deleteRunCorrection(
    runId: string,
    payload: { result_id: string; metric: string }
  ): Promise<unknown>;
  listFinalChecks(suiteId: string): Promise<FinalCheckOverview>;
  runFinalCheck(
    suiteId: string,
    payload: CreateFinalCheckRequest
  ): Promise<FinalCheckDetail>;
  getFinalCheck(suiteId: string, checkId: string): Promise<FinalCheckDetail>;
  createComparison(payload: CreateComparisonRequest): Promise<ComparisonReport>;
  listComparisons(limit?: number): Promise<ComparisonListItem[]>;
  getComparison(comparisonId: string): Promise<ComparisonReport>;
  createGate(payload: CreateGateRequest): Promise<GateReport>;
  listGates(limit?: number): Promise<GateListItem[]>;
  getGate(gateId: string): Promise<GateReport>;
  createAgentSuite(
    appId: string,
    pack: Record<string, unknown>
  ): Promise<{ suite_id: string; cases: number }>;
  createConversationSuite(
    appId: string,
    pack: Record<string, unknown>
  ): Promise<{ suite_id: string; cases: number; warning?: string | null }>;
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
  }>;
  generateSuite(
    appId: string,
    payload: GenerateSuiteRequest
  ): Promise<GenerateSuiteResponse>;
  getSuiteGeneration(suiteId: string): Promise<SuiteGenerationStatus>;
  analyseRepository(appId: string, url: string): Promise<RepoAnalysisResponse>;
  takeRepoFindings(
    appId: string,
    payload: RepoTakeRequest
  ): Promise<RepoTakeResponse>;
  previewRepoAi(appId: string, url: string): Promise<RepoAiPreviewResponse>;
  startRepoAi(
    appId: string,
    payload: RepoAiStartRequest
  ): Promise<RepoAiStartResponse>;
  getRepoAiJob(appId: string, jobId: string): Promise<RepoAiJobStatus>;
}

export interface RepoAiTextWarning {
  line: number | null;
  sentence: string | null;
  why: string;
}

export interface RepoAiPreviewText {
  id: string;
  kind: "system_prompt" | "document" | string;
  file: string;
  line: number | null;
  name: string;
  text: string;
  removed: Array<{ why: string; count: number }>;
  warnings: RepoAiTextWarning[];
}

export interface RepoAiPreviewResponse {
  link: string;
  texts: RepoAiPreviewText[];
  held_back: Array<{ file: string; line: number | null; why: string }>;
  instructions: Array<{ for: string; text: string }>;
  providers: Array<{ name: string; model: string; ready: boolean }>;
  notice: string;
  fingerprint: string;
  analyses_left_today: number;
}

export interface RepoAiStartRequest {
  url: string;
  fingerprint: string;
  texts: string[];
  confirmed_warnings: string[];
  allow_external_llm: true;
}

export interface RepoAiStartResponse {
  job: string;
  llm_requests_at_most: number;
  analyses_left_today: number;
}

export interface RepoAiResultFact {
  id: string;
  question: string;
  answer: string;
  required: Array<string | string[]>;
  language: "en" | "ta" | "hi" | string;
  source_name: string | null;
  sentence: string;
  conflicts_with: string[];
}

export interface RepoAiResult {
  facts: RepoAiResultFact[];
  about: {
    purpose?: string;
    users?: string;
    languages?: string[];
    allowed_topics?: string[];
    forbidden_topics?: string[];
    off_topic?: string;
  };
  off_topic_questions: Array<{ question: string; sentence: string }>;
  dropped: Array<{ question?: string | null; answer?: string | null; why: string }>;
  dropped_count: number;
  warnings: string[];
  incomplete: string | null;
  llm_requests: number;
  models: string[];
}

export interface RepoAiJobStatus {
  status: "running" | "failed" | "done";
  detail?: string;
  result?: RepoAiResult;
}

export interface RepoSuggestedFact {
  key: string;
  file: string;
  question: string;
  answer: string;
  required: Array<string | string[]>;
  language: "en" | "ta" | "hi" | string;
  status: "new" | "same" | "differs";
  current: {
    id: string;
    question: string;
    answer: string;
    required: Array<string | string[]>;
    confirmed: boolean;
  } | null;
}

export interface RepoSuggestions {
  link: string;
  facts: RepoSuggestedFact[];
  off_topic_questions: Array<{
    key: string;
    file: string;
    text: string;
    in_profile: boolean;
  }>;
  documents_without_facts: Array<{ file: string; why: string }>;
  tools: Array<{
    name: string;
    changes: boolean;
    asks_first: boolean;
    in_profile: boolean;
  }>;
  connection: {
    current: {
      message_field: string | null;
      reply_path: string | null;
      own_template: boolean;
    };
    choices: Array<{
      key: string;
      method: "POST" | string;
      path: string;
      file: string;
      line: number;
      message_field: string | null;
      reply_path: string | null;
    }>;
  };
}

export interface RepoTakeRequest {
  url: string;
  confirmed: true;
  facts?: Array<{
    key: string;
    replaces?: string;
    old_answer?: string;
  }>;
  off_topic_questions?: string[];
  tools?: string[];
  connection?: {
    key: string;
    old_message_field: string | null;
    old_reply_path: string | null;
  };
  agent_pack?: string[];
}

export interface RepoTakeResponse {
  saved: {
    facts_added: number;
    facts_replaced: number;
    tools_added: string[];
    off_topic_questions_added: number;
    connection: {
      message_field?: { old: string | null; new: string | null };
      reply_path?: { old: string | null; new: string | null };
    } | null;
  };
  agent_pack: Record<string, unknown> | null;
  analyses_left_today: number;
}

export interface RepoAnalysisResponse {
  repository: {
    owner: string;
    repo: string;
    ref: string;
    commit: string;
    folder: string;
  };
  files: { in_folder: number; read: number };
  secrets: Array<{ kind: string; file: string; line: number }>;
  libraries: Array<{ name: string; file: string }>;
  services: Array<{ name: string; file: string }>;
  prompts: Array<{
    file: string;
    line: number;
    name: string;
    characters: number | null;
    built_in_code: boolean;
    also: Array<{ file: string; line: number; name: string }>;
  }>;
  private_phrases: Array<{ phrase: string; file: string; line: number }>;
  private_unclear: Array<{ file: string; line: number }>;
  private_sections: Array<{
    file: string;
    line: number;
    last_line: number | null;
  }>;
  settings: Array<{
    setting: string;
    value: string | number;
    file: string;
    line: number;
  }>;
  tools: Array<{
    name: string;
    file: string;
    line: number;
    changes: boolean;
    asks_first: boolean;
  }>;
  documents: Array<{
    file: string;
    bytes: number;
    not_to_send: string | null;
  }>;
  documents_not_listed: number;
  routes: Array<{
    file: string;
    line: number;
    method: "POST" | "WEBSOCKET" | string;
    path: string;
    body_field: string | null;
    reply_path: string | null;
  }>;
  concerns: Array<{
    check: string;
    file: string | null;
    line: number | null;
  }>;
  not_read: {
    complete: boolean;
    could_not_be_checked: string[];
    skipped: Array<{ reason: string; files: number; examples: string[] }>;
  };
  not_done: string[];
  analyses_left_today: number;
  suggestions?: RepoSuggestions | null;
}
