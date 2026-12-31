import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiClient,
  ComparisonListItem,
  ComparisonReport,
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
import { ComparisonReportView, VerdictBadge } from "./ComparisonReportView";

interface ComparePageProps {
  client: ApiClient;
}

const PAST_ITEMS_STEP = 10;

export function ComparePage({ client }: ComparePageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [comparisons, setComparisons] = useState<ComparisonListItem[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ComparisonReport | null>(null);
  const [loadingSelected, setLoadingSelected] = useState(false);
  const [visibleCount, setVisibleCount] = useState(PAST_ITEMS_STEP);
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const reportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!comparing) {
      setElapsedSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [comparing]);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [runList, comparisonList] = await Promise.all([
        client.listRuns(),
        client.listComparisons(),
      ]);
      setRuns(runList);
      setComparisons(comparisonList);
      if (runList.length >= 1) {
        const pair = pickComparablePair(runList);
        setBaselineId((prev) =>
          runList.some((r) => r.id === prev) ? prev : pair.baselineId
        );
        setCandidateId((prev) => {
          if (runList.some((r) => r.id === prev)) return prev;
          return pair.candidateId;
        });
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load comparisons"));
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

  async function handleCompare() {
    if (!baselineId || !candidateId) return;
    setComparing(true);
    setSelectedId(null);
    setError(null);
    scrollToReport();
    try {
      const report = await client.createComparison({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
      });
      setSelected(report);
      setSelectedId(report.id);
      const refreshed = await client.listComparisons();
      setComparisons(refreshed);
      scrollToReport();
    } catch (err: unknown) {
      const message = formatApiError(err, "Failed to create comparison");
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
      setComparing(false);
    }
  }

  async function handleOpenComparison(id: string) {
    setError(null);
    setSelectedId(id);
    setSelected(null);
    setLoadingSelected(true);
    scrollToReport();
    try {
      const report = await client.getComparison(id);
      setSelected(report);
      scrollToReport();
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load comparison"));
    } finally {
      setLoadingSelected(false);
    }
  }

  const visibleComparisons = comparisons.slice(0, visibleCount);
  const selectedSuiteId =
    selected?.suite_id ??
    runs.find((r) => r.id === selected?.baseline_run_id)?.suite_id ??
    null;

  return (
    <section className="panel" aria-labelledby="compare-heading">
      <div className="panel-header">
        <div>
          <h2 id="compare-heading">Compare</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Pick two different runs from the same
            suite and click <strong>Compare</strong> to see what improved or got
            worse. Use <strong>Gate</strong> for a release decision.
          </p>
        </div>
      </div>

      {loading && (
        <div className="state-box" role="status">
          Loading comparisons…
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
                {runs.map((r) => (
                  <option key={`base-${r.id}`} value={r.id}>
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
                  <option key={`cand-${r.id}`} value={r.id}>
                    {formatRunOptionLabel(r)}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              className="btn-primary compare-btn"
              disabled={!baselineId || !candidateId || comparing}
              onClick={handleCompare}
            >
              {comparing ? "Comparing…" : "Compare"}
            </button>
            {!comparing && (!baselineId || !candidateId) && (
              <span className="muted small-note">
                Select a baseline and candidate run from the same suite.
              </span>
            )}
          </div>

          {comparing && (
            <div
              className="state-box state-info"
              role="status"
              data-testid="compare-working"
            >
              Working… this can take up to a minute ({elapsedSeconds}s elapsed)
            </div>
          )}

          <div ref={reportRef} data-testid="comparison-report-area">
            {loadingSelected && (
              <div className="state-box" role="status">
                Loading comparison…
              </div>
            )}
            {!loadingSelected && selected && (
              <div className="compare-section">
                <h3>{formatRunPairHeading(selected)}</h3>
                <ComparisonReportView
                  report={selected}
                  client={client}
                  suiteId={selectedSuiteId}
                />
              </div>
            )}
          </div>

          <div className="compare-section">
            <h3>Past comparisons</h3>
            {comparisons.length === 0 ? (
              <div className="state-box">No comparisons yet.</div>
            ) : (
              <>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Comparison</th>
                        <th>Verdict</th>
                        <th>Baseline</th>
                        <th>Candidate</th>
                        <th>Created</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleComparisons.map((item) => {
                        const isSelected = selectedId === item.id;
                        return (
                          <tr
                            key={item.id}
                            className={isSelected ? "row-selected" : ""}
                            data-testid={`comparison-row-${item.id}`}
                          >
                            <td>
                              <button
                                type="button"
                                className="link-btn"
                                onClick={() => handleOpenComparison(item.id)}
                              >
                                {formatRunPairHeading(item)}
                              </button>
                            </td>
                            <td>
                              <VerdictBadge verdict={item.verdict} />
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
                {comparisons.length > visibleCount && (
                  <div className="show-more-wrap">
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setVisibleCount((c) => c + PAST_ITEMS_STEP)
                      }
                    >
                      Show more ({comparisons.length - visibleCount} remaining)
                    </button>
                    <span className="muted small-note">
                      Showing {visibleComparisons.length} of{" "}
                      {comparisons.length} ({shortId(comparisons[0]?.id)}…)
                    </span>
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
