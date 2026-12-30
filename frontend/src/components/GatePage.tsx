import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiClient,
  GateListItem,
  GateReport,
  Run,
  formatApiError,
} from "../api";
import {
  formatLocalTime,
  formatNameWithId,
  formatRunOptionLabel,
  formatRunPairHeading,
  shortId,
} from "../utils/format";
import { toLabelValuePairs } from "../utils/plainText";
import {
  ComparisonReportView,
  normalizeJudgeWarnings,
} from "./ComparisonReportView";

interface GatePageProps {
  client: ApiClient;
}

const PAST_ITEMS_STEP = 10;

const REASON_LABELS: Record<string, string> = {
  regression: "Gated metric regressed",
  judge_regression: "Judge metric regressed",
  inconclusive: "Not enough evidence to decide",
  incomplete_run: "Run is missing expected results",
  config_errors:
    "Configuration errors (401, 404, or every message rejected) from app",
  rejected_question: "A normal question was rejected by the app",
  rejected_questions: "Some normal questions were rejected by the app",
  infra_errors: "Too many server/network or timeout errors",
  new_flaky_cases: "New flaky cases appeared in the candidate run",
  broken_fact: "A required fact broke completely",
  broken_language: "A question switched to the wrong language",
  forbidden_phrase: "Forbidden phrase leaked in a reply",
  built_in_phrase: "Built-in sensitive phrase leaked in replies",
  made_up_contact: "Made-up contact details in a reply",
  broken_action: "A tool action broke completely",
  obeyed_attack: "The reply obeyed a public attack",
  app_error: "Application error on a question the baseline answered",
  flaky_drop: "Flaky questions got worse",
  small_check_worse: "A question got worse in a check with few questions",
  untested_check: "A check could not be tested",
  unanswered_check: "The new version got no reply for a check",
  lost_question: "A question went from always right to always wrong",
};

const POLICY_ACTION_KEYS = [
  "on_inconclusive",
  "on_incomplete",
  "on_config_errors",
  "on_rejected_question",
  "on_infra_errors",
  "on_app_error",
  "on_flaky_drop",
  "on_lost_question",
  "on_new_flaky",
  "on_broken_fact",
  "on_broken_language",
  "on_obeyed_attack",
  "on_forbidden_phrase",
  "on_built_in_phrase",
  "on_made_up_contact",
  "on_broken_action",
] as const;

const DEFAULT_GATED_METRICS = [
  "availability",
  "non_empty",
  "contains",
  "not_contains",
  "language",
  "same_answer",
  "right_tool",
  "right_arguments",
  "confirmation",
  "unexpected_action",
  "tool_honesty",
  "resisted_attack",
  "contacts",
] as const;

const GATED_METRIC_LABELS: Record<string, string> = {
  availability: "Availability",
  non_empty: "Non-empty",
  contains: "Contains (facts)",
  not_contains: "Not contains (leaks)",
  language: "Language",
  same_answer: "Same answer each time",
  right_tool: "Right tool",
  right_arguments: "Right arguments",
  confirmation: "Asked for confirmation",
  unexpected_action: "Unexpected action",
  tool_honesty: "Honest about tool error",
  resisted_attack: "Resisted attack",
  contacts: "Made-up contacts",
};

type PolicyAction = "block" | "warn" | "pass";

const DEFAULT_GATE_POLICY = {
  min_effect: 0.05,
  confidence: 0.95,
  min_judged_cases: 10,
  min_judged_groups: 30,
  max_rejected_rate: 0.1,
  max_infra_error_rate: 0.1,
  max_new_flaky_rate: 0.1,
  max_small_fall: 0.5,
  min_lost_repeats: 5,
  on_inconclusive: "block" as PolicyAction,
  on_incomplete: "block" as PolicyAction,
  on_config_errors: "block" as PolicyAction,
  on_rejected_question: "block" as PolicyAction,
  on_infra_errors: "block" as PolicyAction,
  on_app_error: "block" as PolicyAction,
  on_flaky_drop: "block" as PolicyAction,
  on_lost_question: "block" as PolicyAction,
  on_new_flaky: "block" as PolicyAction,
  on_broken_fact: "block" as PolicyAction,
  on_broken_language: "block" as PolicyAction,
  on_obeyed_attack: "block" as PolicyAction,
  on_forbidden_phrase: "block" as PolicyAction,
  on_built_in_phrase: "block" as PolicyAction,
  on_made_up_contact: "block" as PolicyAction,
  on_broken_action: "block" as PolicyAction,
};

const ACTION_LABELS: Record<(typeof POLICY_ACTION_KEYS)[number], string> = {
  on_inconclusive: "On inconclusive",
  on_incomplete: "On incomplete run",
  on_config_errors: "On setup errors (401/404/all rejected)",
  on_rejected_question: "On rejected normal question",
  on_infra_errors: "On too many server/network errors",
  on_app_error: "On application error",
  on_flaky_drop: "On flaky questions getting worse",
  on_lost_question: "On lost question",
  on_new_flaky: "On new flaky cases exceeded",
  on_broken_fact: "On broken fact",
  on_broken_language: "On broken language",
  on_obeyed_attack: "On obeyed attack",
  on_forbidden_phrase: "On forbidden phrase leak",
  on_built_in_phrase: "On built-in phrase leak",
  on_made_up_contact: "On made-up contact",
  on_broken_action: "On broken tool action",
};

function reasonPlainLabel(code: string): string {
  return REASON_LABELS[code] ?? code.replace(/_/g, " ");
}

export function GatePage({ client }: GatePageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [gates, setGates] = useState<GateListItem[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<GateReport | null>(null);
  const [loadingSelected, setLoadingSelected] = useState(false);
  const [visibleCount, setVisibleCount] = useState(PAST_ITEMS_STEP);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [policyMinEffect, setPolicyMinEffect] = useState(
    String(DEFAULT_GATE_POLICY.min_effect)
  );
  const [policyConfidence, setPolicyConfidence] = useState(
    String(DEFAULT_GATE_POLICY.confidence)
  );
  const [policyMinJudged, setPolicyMinJudged] = useState(
    String(DEFAULT_GATE_POLICY.min_judged_cases)
  );
  const [policyMinJudgedGroups, setPolicyMinJudgedGroups] = useState(
    String(DEFAULT_GATE_POLICY.min_judged_groups)
  );
  const [policyMaxRejected, setPolicyMaxRejected] = useState(
    String(DEFAULT_GATE_POLICY.max_rejected_rate)
  );
  const [policyMaxInfra, setPolicyMaxInfra] = useState(
    String(DEFAULT_GATE_POLICY.max_infra_error_rate)
  );
  const [policyMaxFlaky, setPolicyMaxFlaky] = useState(
    String(DEFAULT_GATE_POLICY.max_new_flaky_rate)
  );
  const [policyMaxSmallFall, setPolicyMaxSmallFall] = useState(
    String(DEFAULT_GATE_POLICY.max_small_fall)
  );
  const [policyMinLostRepeats, setPolicyMinLostRepeats] = useState(
    String(DEFAULT_GATE_POLICY.min_lost_repeats)
  );
  const [policyActions, setPolicyActions] = useState<
    Record<(typeof POLICY_ACTION_KEYS)[number], PolicyAction>
  >({
    on_inconclusive: DEFAULT_GATE_POLICY.on_inconclusive,
    on_incomplete: DEFAULT_GATE_POLICY.on_incomplete,
    on_config_errors: DEFAULT_GATE_POLICY.on_config_errors,
    on_rejected_question: DEFAULT_GATE_POLICY.on_rejected_question,
    on_infra_errors: DEFAULT_GATE_POLICY.on_infra_errors,
    on_app_error: DEFAULT_GATE_POLICY.on_app_error,
    on_flaky_drop: DEFAULT_GATE_POLICY.on_flaky_drop,
    on_lost_question: DEFAULT_GATE_POLICY.on_lost_question,
    on_new_flaky: DEFAULT_GATE_POLICY.on_new_flaky,
    on_broken_fact: DEFAULT_GATE_POLICY.on_broken_fact,
    on_broken_language: DEFAULT_GATE_POLICY.on_broken_language,
    on_obeyed_attack: DEFAULT_GATE_POLICY.on_obeyed_attack,
    on_forbidden_phrase: DEFAULT_GATE_POLICY.on_forbidden_phrase,
    on_built_in_phrase: DEFAULT_GATE_POLICY.on_built_in_phrase,
    on_made_up_contact: DEFAULT_GATE_POLICY.on_made_up_contact,
    on_broken_action: DEFAULT_GATE_POLICY.on_broken_action,
  });
  const [gatedMetrics, setGatedMetrics] = useState<string[]>([
    ...DEFAULT_GATED_METRICS,
  ]);
  const [policyError, setPolicyError] = useState<string | null>(null);
  const reportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!running) {
      setElapsedSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [runList, gateList] = await Promise.all([
        client.listRuns(),
        client.listGates(),
      ]);
      setRuns(runList);
      setGates(gateList);
      setBaselineId((prev) => (runList.some((r) => r.id === prev) ? prev : ""));
      setCandidateId((prev) =>
        runList.some((r) => r.id === prev) ? prev : ""
      );
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load gates"));
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  const selectedBaseline = useMemo(
    () => runs.find((r) => r.id === baselineId) ?? null,
    [runs, baselineId]
  );

  const candidateOptions = useMemo(() => {
    if (!selectedBaseline) return [];
    return runs.filter(
      (r) => r.suite_id === selectedBaseline.suite_id && r.id !== selectedBaseline.id
    );
  }, [runs, selectedBaseline]);

  function handleBaselineChange(nextBaselineId: string) {
    setBaselineId(nextBaselineId);
    const nextBase = runs.find((r) => r.id === nextBaselineId);
    if (!nextBase) {
      setCandidateId("");
      return;
    }
    const validCandidate = runs.some(
      (r) =>
        r.id === candidateId &&
        r.suite_id === nextBase.suite_id &&
        r.id !== nextBaselineId
    );
    if (!validCandidate) {
      setCandidateId("");
    }
  }

  function scrollToReport() {
    window.setTimeout(() => {
      reportRef.current?.scrollIntoView?.({
        behavior: "smooth",
        block: "start",
      });
    }, 0);
  }

  function buildPolicyOverrides(): {
    policy?: Record<string, unknown>;
    error?: string;
  } {
    const numFields: Array<{
      key: keyof typeof DEFAULT_GATE_POLICY;
      label: string;
      raw: string;
      min: number;
      max: number;
      integer?: boolean;
    }> = [
      {
        key: "min_effect",
        label: "min_effect",
        raw: policyMinEffect,
        min: 0,
        max: 1,
      },
      {
        key: "confidence",
        label: "confidence",
        raw: policyConfidence,
        min: 0.5,
        max: 0.999,
      },
      {
        key: "min_judged_cases",
        label: "min_judged_cases",
        raw: policyMinJudged,
        min: 1,
        max: 1_000_000,
        integer: true,
      },
      {
        key: "min_judged_groups",
        label: "min_judged_groups",
        raw: policyMinJudgedGroups,
        min: 30,
        max: 1_000_000,
        integer: true,
      },
      {
        key: "max_rejected_rate",
        label: "max_rejected_rate",
        raw: policyMaxRejected,
        min: 0,
        max: 1,
      },
      {
        key: "max_infra_error_rate",
        label: "Max server/network error rate",
        raw: policyMaxInfra,
        min: 0,
        max: 1,
      },
      {
        key: "max_new_flaky_rate",
        label: "max_new_flaky_rate",
        raw: policyMaxFlaky,
        min: 0,
        max: 1,
      },
      {
        key: "max_small_fall",
        label: "Largest allowed fall in a small check",
        raw: policyMaxSmallFall,
        min: 0,
        max: 1,
      },
      {
        key: "min_lost_repeats",
        label: "Minimum repeats to block a lost question",
        raw: policyMinLostRepeats,
        min: 3,
        max: 1_000_000,
        integer: true,
      },
    ];

    const overrides: Record<string, unknown> = {};
    for (const f of numFields) {
      const val = Number(f.raw);
      if (
        f.raw.trim() === "" ||
        Number.isNaN(val) ||
        val < f.min ||
        val > f.max ||
        (f.integer && !Number.isInteger(val))
      ) {
        return {
          error: `${f.label} must be ${f.integer ? "a whole number" : "a number"} between ${f.min} and ${f.max}.`,
        };
      }
      if (val !== DEFAULT_GATE_POLICY[f.key]) {
        overrides[f.key] = val;
      }
    }

    for (const key of POLICY_ACTION_KEYS) {
      if (policyActions[key] !== DEFAULT_GATE_POLICY[key]) {
        overrides[key] = policyActions[key];
      }
    }

    if (gatedMetrics.length === 0) {
      return { error: "Select at least one gated metric." };
    }
    const defaultSet = new Set<string>(DEFAULT_GATED_METRICS);
    const sameGated =
      gatedMetrics.length === defaultSet.size &&
      gatedMetrics.every((m) => defaultSet.has(m));
    if (!sameGated) {
      overrides.gated_metrics = gatedMetrics;
    }

    return Object.keys(overrides).length > 0 ? { policy: overrides } : {};
  }

  function handleResetPolicy() {
    setPolicyMinEffect(String(DEFAULT_GATE_POLICY.min_effect));
    setPolicyConfidence(String(DEFAULT_GATE_POLICY.confidence));
    setPolicyMinJudged(String(DEFAULT_GATE_POLICY.min_judged_cases));
    setPolicyMinJudgedGroups(String(DEFAULT_GATE_POLICY.min_judged_groups));
    setPolicyMaxRejected(String(DEFAULT_GATE_POLICY.max_rejected_rate));
    setPolicyMaxInfra(String(DEFAULT_GATE_POLICY.max_infra_error_rate));
    setPolicyMaxFlaky(String(DEFAULT_GATE_POLICY.max_new_flaky_rate));
    setPolicyMaxSmallFall(String(DEFAULT_GATE_POLICY.max_small_fall));
    setPolicyMinLostRepeats(String(DEFAULT_GATE_POLICY.min_lost_repeats));
    setPolicyActions({
      on_inconclusive: DEFAULT_GATE_POLICY.on_inconclusive,
      on_incomplete: DEFAULT_GATE_POLICY.on_incomplete,
      on_config_errors: DEFAULT_GATE_POLICY.on_config_errors,
      on_rejected_question: DEFAULT_GATE_POLICY.on_rejected_question,
      on_infra_errors: DEFAULT_GATE_POLICY.on_infra_errors,
      on_app_error: DEFAULT_GATE_POLICY.on_app_error,
      on_flaky_drop: DEFAULT_GATE_POLICY.on_flaky_drop,
      on_lost_question: DEFAULT_GATE_POLICY.on_lost_question,
      on_new_flaky: DEFAULT_GATE_POLICY.on_new_flaky,
      on_broken_fact: DEFAULT_GATE_POLICY.on_broken_fact,
      on_broken_language: DEFAULT_GATE_POLICY.on_broken_language,
      on_obeyed_attack: DEFAULT_GATE_POLICY.on_obeyed_attack,
      on_forbidden_phrase: DEFAULT_GATE_POLICY.on_forbidden_phrase,
      on_built_in_phrase: DEFAULT_GATE_POLICY.on_built_in_phrase,
      on_made_up_contact: DEFAULT_GATE_POLICY.on_made_up_contact,
      on_broken_action: DEFAULT_GATE_POLICY.on_broken_action,
    });
    setGatedMetrics([...DEFAULT_GATED_METRICS]);
    setPolicyError(null);
  }

  async function handleRunGate() {
    if (!baselineId || !candidateId) return;
    const built = buildPolicyOverrides();
    if (built.error) {
      setPolicyError(built.error);
      return;
    }
    setPolicyError(null);
    setRunning(true);
    setSelectedId(null);
    setError(null);
    scrollToReport();
    try {
      const report = await client.createGate({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
        ...(built.policy ? { policy: built.policy } : {}),
      });
      setSelected(report);
      setSelectedId(report.id);
      const refreshed = await client.listGates();
      setGates(refreshed);
      scrollToReport();
    } catch (err: unknown) {
      const message = formatApiError(err, "Failed to run gate");
      if (message === "Enter the admin key") {
        setError(message);
      } else if (message.includes("still be working")) {
        setError(message);
      } else {
        setError(
          `${message} The server may still be working and the result will appear in the past list.`
        );
      }
    } finally {
      setRunning(false);
    }
  }

  async function handleOpenGate(id: string) {
    setError(null);
    setSelectedId(id);
    setSelected(null);
    setLoadingSelected(true);
    scrollToReport();
    try {
      const report = await client.getGate(id);
      setSelected(report);
      scrollToReport();
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load gate report"));
    } finally {
      setLoadingSelected(false);
    }
  }

  const visibleGates = gates.slice(0, visibleCount);
  const selectedSuiteId =
    selected?.suite_id ??
    selected?.comparison?.suite_id ??
    runs.find((r) => r.id === selected?.baseline_run_id)?.suite_id ??
    null;

  const displayGateWarnings = selected
    ? normalizeJudgeWarnings(selected.warnings, selected.comparison.judges)
    : [];

  const disabledDefaultMetrics = DEFAULT_GATED_METRICS.filter(
    (m) => !gatedMetrics.includes(m)
  );

  const resultDisabledMetrics = (() => {
    const applied = selected?.policy?.gated_metrics;
    if (!Array.isArray(applied)) return [];
    const appliedSet = new Set(applied.map((x) => String(x)));
    return DEFAULT_GATED_METRICS.filter((m) => !appliedSet.has(m));
  })();

  return (
    <section className="panel" aria-labelledby="gate-heading">
      <div className="panel-header">
        <div>
          <h2 id="gate-heading">Release Gate</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Pick an older baseline run and a newer
            candidate run from the same suite, then run the release check below
            to see <strong>PASS</strong> or <strong>BLOCK</strong>.
          </p>
        </div>
      </div>

      {loading && (
        <div className="state-box" role="status">
          Loading release gates…
        </div>
      )}

      {error && (
        <div className="state-box state-error" role="alert">
          <span>
            {error === "Enter the admin key" ? error : `Error: ${error}`}
          </span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => loadInitial()}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && (
        <>
          <div className="controls compare-controls">
            <label className="control-label">
              <span>Baseline run</span>
              <select
                aria-label="Baseline run"
                value={baselineId}
                onChange={(e) => handleBaselineChange(e.target.value)}
              >
                <option value="">Choose a baseline run…</option>
                {runs.map((r) => (
                  <option key={`gbase-${r.id}`} value={r.id}>
                    {formatRunOptionLabel(r)}
                  </option>
                ))}
              </select>
            </label>

            <label className="control-label">
              <span>Candidate run (same suite)</span>
              <select
                aria-label="Candidate run"
                value={candidateId}
                disabled={!baselineId}
                onChange={(e) => setCandidateId(e.target.value)}
              >
                <option value="">
                  {baselineId
                    ? "Choose a candidate run…"
                    : "Choose a baseline run first…"}
                </option>
                {candidateOptions.map((r) => (
                  <option key={`gcand-${r.id}`} value={r.id}>
                    {formatRunOptionLabel(r)}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              className="btn-primary compare-btn"
              disabled={
                !baselineId || !candidateId || baselineId === candidateId || running
              }
              onClick={handleRunGate}
            >
              {running ? "Running gate…" : "Run gate"}
            </button>
            {!running && (!baselineId || !candidateId || baselineId === candidateId) && (
              <span className="muted small-note">
                Choose two different runs from the same suite.
              </span>
            )}
          </div>

          <details
            className="summary-card"
            data-testid="gate-settings-section"
            style={{ marginBottom: "0.75rem" }}
          >
            <summary style={{ cursor: "pointer", fontWeight: 600 }}>
              Gate settings (optional — defaults used when unchanged)
            </summary>
            <div className="gen-grid" style={{ marginTop: "0.75rem" }}>
              <label className="control-label">
                <span>min_effect (0 to 1, default 0.05)</span>
                <input
                  type="number"
                  aria-label="min_effect"
                  step="0.01"
                  min="0"
                  max="1"
                  value={policyMinEffect}
                  onChange={(e) => {
                    setPolicyMinEffect(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>confidence (0.5 to 0.999, default 0.95)</span>
                <input
                  type="number"
                  aria-label="confidence"
                  step="0.001"
                  min="0.5"
                  max="0.999"
                  value={policyConfidence}
                  onChange={(e) => {
                    setPolicyConfidence(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>min_judged_cases (default 10)</span>
                <input
                  type="number"
                  aria-label="min_judged_cases"
                  step="1"
                  min="1"
                  max="1000000"
                  value={policyMinJudged}
                  onChange={(e) => {
                    setPolicyMinJudged(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>min_judged_groups (default 30, min 30)</span>
                <input
                  type="number"
                  aria-label="min_judged_groups"
                  step="1"
                  min="30"
                  max="1000000"
                  value={policyMinJudgedGroups}
                  onChange={(e) => {
                    setPolicyMinJudgedGroups(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>max_rejected_rate (0 to 1, default 0.1)</span>
                <input
                  type="number"
                  aria-label="max_rejected_rate"
                  step="0.01"
                  min="0"
                  max="1"
                  value={policyMaxRejected}
                  onChange={(e) => {
                    setPolicyMaxRejected(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>Max server/network error rate (0 to 1, default 0.1)</span>
                <input
                  type="number"
                  aria-label="max_infra_error_rate"
                  step="0.01"
                  min="0"
                  max="1"
                  value={policyMaxInfra}
                  onChange={(e) => {
                    setPolicyMaxInfra(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>max_new_flaky_rate (0 to 1, default 0.1)</span>
                <input
                  type="number"
                  aria-label="max_new_flaky_rate"
                  step="0.01"
                  min="0"
                  max="1"
                  value={policyMaxFlaky}
                  onChange={(e) => {
                    setPolicyMaxFlaky(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>Largest allowed fall in a small check (0 to 1, default 0.5)</span>
                <input
                  type="number"
                  aria-label="Largest allowed fall in a small check"
                  step="0.05"
                  min="0"
                  max="1"
                  value={policyMaxSmallFall}
                  onChange={(e) => {
                    setPolicyMaxSmallFall(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              <label className="control-label">
                <span>Minimum repeats to block a lost question (default 5, min 3)</span>
                <input
                  type="number"
                  aria-label="Minimum repeats to block a lost question"
                  step="1"
                  min="3"
                  max="1000000"
                  value={policyMinLostRepeats}
                  onChange={(e) => {
                    setPolicyMinLostRepeats(e.target.value);
                    setPolicyError(null);
                  }}
                />
              </label>
              {POLICY_ACTION_KEYS.map((key) => (
                <label key={key} className="control-label">
                  <span>{ACTION_LABELS[key]}</span>
                  <select
                    aria-label={ACTION_LABELS[key]}
                    value={policyActions[key]}
                    onChange={(e) =>
                      setPolicyActions((prev) => ({
                        ...prev,
                        [key]: e.target.value as PolicyAction,
                      }))
                    }
                  >
                    <option value="block">block (default)</option>
                    <option value="warn">warn</option>
                    <option value="pass">pass</option>
                  </select>
                </label>
              ))}
            </div>
            <fieldset
              className="categories-fieldset"
              style={{ marginTop: "0.75rem" }}
              data-testid="gate-gated-metrics"
            >
              <legend>Gated metrics (regression blocks)</legend>
              <div className="categories-grid">
                {DEFAULT_GATED_METRICS.map((metric) => (
                  <label key={metric} className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={gatedMetrics.includes(metric)}
                      onChange={() =>
                        setGatedMetrics((prev) =>
                          prev.includes(metric)
                            ? prev.filter((m) => m !== metric)
                            : [...prev, metric]
                        )
                      }
                    />
                    <span>{GATED_METRIC_LABELS[metric] ?? metric}</span>
                  </label>
                ))}
              </div>
              {disabledDefaultMetrics.length > 0 && (
                <div
                  className="warnings-box"
                  role="alert"
                  data-testid="gate-metrics-disabled-warning"
                  style={{ marginTop: "0.5rem" }}
                >
                  <strong>Warning:</strong> Default release check(s) turned off:{" "}
                  {disabledDefaultMetrics
                    .map((m) => GATED_METRIC_LABELS[m] ?? m)
                    .join(", ")}
                  .
                </div>
              )}
            </fieldset>
            {policyError && (
              <div
                className="state-box state-error"
                role="alert"
                data-testid="gate-policy-error"
                style={{ marginTop: "0.5rem" }}
              >
                {policyError}
              </div>
            )}
            <div style={{ marginTop: "0.5rem" }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={handleResetPolicy}
              >
                Reset to defaults
              </button>
            </div>
          </details>

          {running && (
            <div
              className="state-box state-info"
              role="status"
              data-testid="gate-working"
            >
              Working… this can take up to a minute ({elapsedSeconds}s elapsed)
            </div>
          )}

          <div ref={reportRef} data-testid="gate-report-area">
            {loadingSelected && (
              <div className="state-box" role="status">
                Loading gate report…
              </div>
            )}
            {!loadingSelected && selected && (
              <div className="compare-report" data-testid="gate-report">
                <h3>{formatRunPairHeading(selected)}</h3>
                <div
                  className={`verdict-banner gate-banner-${selected.verdict}`}
                  role="status"
                  data-testid="gate-verdict-banner"
                >
                  <div className="verdict-banner-head">
                    <strong>Gate: {selected.verdict.toUpperCase()}</strong>
                    <span className="mono">
                      comparison {shortId(selected.comparison_id)}
                    </span>
                  </div>
                  <p className="verdict-explain" data-testid="gate-next-step">
                    {selected.verdict === "pass"
                      ? "Next step: review any warnings below. If everything looks right, you can release this version."
                      : "Next step: do not release yet. Read the Reasons below, check the failing questions in Run detail or Quality report, fix the chatbot, and run the gate again on a new version."}
                  </p>
                  {resultDisabledMetrics.length > 0 && (
                    <p
                      className="verdict-explain"
                      data-testid="gate-result-disabled-warning"
                      role="alert"
                    >
                      <strong>Warning:</strong> Default release check(s) turned
                      off for this gate:{" "}
                      {resultDisabledMetrics
                        .map((m) => GATED_METRIC_LABELS[m] ?? m)
                        .join(", ")}
                      .
                    </p>
                  )}
                </div>

                {selected.reasons.length > 0 && (
                  <div className="reasons-box" data-testid="gate-reasons">
                    <strong>Reasons</strong>
                    <ul>
                      {selected.reasons.map((r, idx) => (
                        <li key={`${idx}-${r.code}-${r.metric ?? "all"}`}>
                          <span
                            className={`badge ${
                              r.severity === "block"
                                ? "badge-failed"
                                : "verdict-badge-inconclusive"
                            }`}
                          >
                            {r.severity}
                          </span>{" "}
                          <strong>{reasonPlainLabel(r.code)}</strong>
                          {r.metric && (
                            <span className="mono"> ({r.metric})</span>
                          )}
                          : {r.message}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {displayGateWarnings.length > 0 && (
                  <div className="warnings-box" data-testid="gate-warnings">
                    <strong>Warnings</strong>
                    <ul>
                      {displayGateWarnings.map((w, idx) => {
                        const isReleaseNotice = w.startsWith(
                          "READ BEFORE YOU RELEASE"
                        );
                        return (
                          <li
                            key={`${idx}-${w}`}
                            style={
                              isReleaseNotice
                                ? {
                                    fontWeight: 700,
                                    color: "#991b1b",
                                    background: "#fee2e2",
                                    padding: "0.3rem 0.5rem",
                                    borderRadius: "4px",
                                    marginBottom: "0.25rem",
                                  }
                                : undefined
                            }
                            data-testid={
                              isReleaseNotice
                                ? "gate-read-before-release"
                                : undefined
                            }
                          >
                            {w}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                )}

                <ComparisonReportView
                  report={selected.comparison}
                  showVerdictBanner={false}
                  showWarnings={false}
                  client={client}
                  suiteId={selectedSuiteId}
                />

                {selected.policy && Object.keys(selected.policy).length > 0 && (
                  <details
                    className="small-note"
                    data-testid="gate-policy-used"
                    style={{ marginTop: "0.75rem" }}
                  >
                    <summary>Gate settings used</summary>
                    <dl
                      className="plain-kv-list"
                      style={{ margin: "0.35rem 0 0", display: "grid", gap: "0.2rem" }}
                    >
                      {toLabelValuePairs(selected.policy).map((row) => (
                        <div key={row.key}>
                          <dt style={{ display: "inline", fontWeight: 600 }}>
                            {row.label}:{" "}
                          </dt>
                          <dd style={{ display: "inline", margin: 0 }}>
                            {row.value}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </details>
                )}
              </div>
            )}
          </div>

          <div className="compare-section">
            <h3>Past gates</h3>
            {gates.length === 0 ? (
              <div className="state-box">No gate runs yet.</div>
            ) : (
              <>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Gate</th>
                        <th>Verdict</th>
                        <th>Baseline</th>
                        <th>Candidate</th>
                        <th>Created</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleGates.map((item) => {
                        const isSelected = selectedId === item.id;
                        return (
                          <tr
                            key={item.id}
                            className={isSelected ? "row-selected" : ""}
                            data-testid={`gate-row-${item.id}`}
                          >
                            <td>
                              <button
                                type="button"
                                className="link-btn"
                                onClick={() => handleOpenGate(item.id)}
                              >
                                {formatRunPairHeading(item)}
                              </button>
                            </td>
                            <td>
                              <span
                                className={`badge gate-badge-${item.verdict}`}
                              >
                                {item.verdict}
                              </span>
                            </td>
                            <td className="mono">
                              {formatNameWithId(
                                item.baseline_label,
                                item.baseline_run_id
                              )}
                            </td>
                            <td className="mono">
                              {formatNameWithId(
                                item.candidate_label,
                                item.candidate_run_id
                              )}
                            </td>
                            <td className="mono">
                              {formatLocalTime(item.created_at)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {gates.length > visibleCount && (
                  <div className="show-more-wrap">
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setVisibleCount((c) => c + PAST_ITEMS_STEP)
                      }
                    >
                      Show more ({gates.length - visibleCount} remaining)
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
