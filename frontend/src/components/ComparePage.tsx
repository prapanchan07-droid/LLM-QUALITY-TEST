import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  ComparisonListItem,
  ComparisonReport,
  Run,
  formatApiError,
} from "../api";
import { ComparisonReportView, VerdictBadge } from "./ComparisonReportView";

interface ComparePageProps {
  client: ApiClient;
}

function formatDate(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? value
    : d.toISOString().replace("T", " ").slice(0, 19);
}

export function ComparePage({ client }: ComparePageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [comparisons, setComparisons] = useState<ComparisonListItem[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [selected, setSelected] = useState<ComparisonReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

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
        setBaselineId((prev) => prev || runList[0].id);
        setCandidateId((prev) => prev || (runList[1]?.id ?? runList[0].id));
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

  async function handleCompare() {
    if (!baselineId || !candidateId) return;
    setComparing(true);
    setError(null);
    try {
      const report = await client.createComparison({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
      });
      setSelected(report);
      const refreshed = await client.listComparisons();
      setComparisons(refreshed);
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
    try {
      const report = await client.getComparison(id);
      setSelected(report);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load comparison"));
    }
  }

  return (
    <section className="panel" aria-labelledby="compare-heading">
      <div className="panel-header">
        <h2 id="compare-heading">Compare</h2>
      </div>

      {loading && <div className="state-box">Loading comparisons…</div>}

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
                onChange={(e) => setBaselineId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={`base-${r.id}`} value={r.id}>
                    {r.id} ({r.status}, {r.counts.results} results)
                  </option>
                ))}
              </select>
            </label>

            <label className="control-label">
              <span>Candidate run</span>
              <select
                aria-label="Candidate run"
                value={candidateId}
                onChange={(e) => setCandidateId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={`cand-${r.id}`} value={r.id}>
                    {r.id} ({r.status}, {r.counts.results} results)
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

          <div className="compare-section">
            <h3>Past comparisons</h3>
            {comparisons.length === 0 ? (
              <div className="state-box">No comparisons yet.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Verdict</th>
                      <th>Baseline</th>
                      <th>Candidate</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparisons.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <button
                            type="button"
                            className="link-btn mono"
                            onClick={() => handleOpenComparison(item.id)}
                          >
                            {item.id}
                          </button>
                        </td>
                        <td>
                          <VerdictBadge verdict={item.verdict} />
                        </td>
                        <td className="mono">{item.baseline_run_id}</td>
                        <td className="mono">{item.candidate_run_id}</td>
                        <td className="mono">{formatDate(item.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {selected && <ComparisonReportView report={selected} />}
        </>
      )}
    </section>
  );
}
