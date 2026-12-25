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
  pickComparablePair,
  shortId,
} from "../utils/format";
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
  config_errors: "Configuration errors (401, 403, or 404) from app",
  infra_errors: "Infrastructure or timeout error rate exceeded limit",
  new_flaky_cases: "New flaky cases appeared in the candidate run",
  broken_fact: "A required fact broke completely",
  forbidden_phrase: "Forbidden phrase leaked in a reply",
  built_in_phrase: "Built-in sensitive phrase leaked in replies",
  broken_action: "A tool action broke completely",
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
      if (runList.length >= 1) {
        const pair = pickComparablePair(runList);
        setBaselineId((prev) =>
          runList.some((r) => r.id === prev) ? prev : pair.baselineId
        );
        setCandidateId((prev) =>
          runList.some((r) => r.id === prev) ? prev : pair.candidateId
        );
      }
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
    if (!selectedBaseline) return runs;
    return runs.filter((r) => r.suite_id === selectedBaseline.suite_id);
  }, [runs, selectedBaseline]);

  function handleBaselineChange(nextBaselineId: string) {
    setBaselineId(nextBaselineId);
    const nextBase = runs.find((r) => r.id === nextBaselineId);
    if (!nextBase) return;
    const sameSuite = runs.filter((r) => r.suite_id === nextBase.suite_id);
    if (!sameSuite.some((r) => r.id === candidateId)) {
      const alt = sameSuite.find((r) => r.id !== nextBaselineId);
      setCandidateId(alt?.id ?? nextBaselineId);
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

  async function handleRunGate() {
    if (!baselineId || !candidateId) return;
    setRunning(true);
    setSelectedId(null);
    setError(null);
    scrollToReport();
    try {
      const report = await client.createGate({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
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

  return (
    <section className="panel" aria-labelledby="gate-heading">
      <div className="panel-header">
        <h2 id="gate-heading">Release Gate</h2>
      </div>

      {loading && <div className="state-box">Loading release gates…</div>}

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
                onChange={(e) => setCandidateId(e.target.value)}
              >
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
              disabled={!baselineId || !candidateId || running}
              onClick={handleRunGate}
            >
              {running ? "Running gate…" : "Run gate"}
            </button>
          </div>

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
                      {displayGateWarnings.map((w, idx) => (
                        <li key={`${idx}-${w}`}>{w}</li>
                      ))}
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
