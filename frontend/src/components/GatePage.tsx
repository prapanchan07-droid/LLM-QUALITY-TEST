import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  GateListItem,
  GateReport,
  Run,
  formatApiError,
} from "../api";
import { ComparisonReportView } from "./ComparisonReportView";

interface GatePageProps {
  client: ApiClient;
}

const REASON_LABELS: Record<string, string> = {
  regression: "Gated metric regressed",
  judge_regression: "Judge metric regressed",
  inconclusive: "Not enough evidence to decide",
  incomplete_run: "Run is missing expected results",
  config_errors: "Configuration errors (401, 403, or 404) from app",
  infra_errors: "Infrastructure or timeout error rate exceeded limit",
  new_flaky_cases: "New flaky cases appeared in the candidate run",
};

function reasonPlainLabel(code: string): string {
  return REASON_LABELS[code] ?? code.replace(/_/g, " ");
}

function formatDate(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? value
    : d.toISOString().replace("T", " ").slice(0, 19);
}

export function GatePage({ client }: GatePageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [gates, setGates] = useState<GateListItem[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [selected, setSelected] = useState<GateReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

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
        setBaselineId((prev) => prev || runList[0].id);
        setCandidateId((prev) => prev || (runList[1]?.id ?? runList[0].id));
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

  async function handleRunGate() {
    if (!baselineId || !candidateId) return;
    setRunning(true);
    setError(null);
    try {
      const report = await client.createGate({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
      });
      setSelected(report);
      const refreshed = await client.listGates();
      setGates(refreshed);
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
    try {
      const report = await client.getGate(id);
      setSelected(report);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load gate report"));
    }
  }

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
                onChange={(e) => setBaselineId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={`gbase-${r.id}`} value={r.id}>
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
                  <option key={`gcand-${r.id}`} value={r.id}>
                    {r.id} ({r.status}, {r.counts.results} results)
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

          <div className="compare-section">
            <h3>Past gates</h3>
            {gates.length === 0 ? (
              <div className="state-box">No gate runs yet.</div>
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
                    {gates.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <button
                            type="button"
                            className="link-btn mono"
                            onClick={() => handleOpenGate(item.id)}
                          >
                            {item.id}
                          </button>
                        </td>
                        <td>
                          <span className={`badge gate-badge-${item.verdict}`}>
                            {item.verdict}
                          </span>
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

          {selected && (
            <div className="compare-report" data-testid="gate-report">
              <div
                className={`verdict-banner gate-banner-${selected.verdict}`}
                role="status"
                data-testid="gate-verdict-banner"
              >
                <div className="verdict-banner-head">
                  <strong>Gate: {selected.verdict.toUpperCase()}</strong>
                  <span className="mono">
                    comparison {selected.comparison_id}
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

              {selected.warnings.length > 0 && (
                <div className="warnings-box" data-testid="gate-warnings">
                  <strong>Warnings</strong>
                  <ul>
                    {selected.warnings.map((w, idx) => (
                      <li key={`${idx}-${w}`}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              <ComparisonReportView
                report={selected.comparison}
                showVerdictBanner={false}
                showWarnings={false}
              />
            </div>
          )}
        </>
      )}
    </section>
  );
}
