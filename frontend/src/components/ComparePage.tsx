import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiClient,
  ComparisonListItem,
  ComparisonMetric,
  ComparisonReport,
  ComparisonVerdict,
  Run,
} from "../api";

interface ComparePageProps {
  client: ApiClient;
}

function formatPct(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

function formatDelta(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  const pct = value * 100;
  return `${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%`;
}

function formatCi(ci: [number, number] | null): string {
  if (!ci) return "—";
  return `[${(ci[0] * 100).toFixed(1)}%, ${(ci[1] * 100).toFixed(1)}%]`;
}

function formatDate(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? value
    : d.toISOString().replace("T", " ").slice(0, 19);
}

function explainInconclusive(report: ComparisonReport): string {
  const notes = Object.values(report.metrics)
    .map((m) => m.note)
    .filter((n): n is string => Boolean(n));
  if (notes.length > 0) {
    return Array.from(new Set(notes)).join(" • ");
  }
  const wide = Object.entries(report.metrics)
    .filter(([, m]) => m.verdict === "inconclusive" && m.delta_ci)
    .map(([name, m]) => `${name}: ${formatCi(m.delta_ci)}`);
  if (wide.length > 0) {
    return `Confidence interval spans beyond ±${(report.min_effect * 100).toFixed(
      1
    )}% (${wide.join(", ")}).`;
  }
  return "Not enough evidence to call a regression, improvement, or no change.";
}

function IntervalBar({
  delta,
  deltaCi,
  minEffect,
}: {
  delta: number | null;
  deltaCi: [number, number] | null;
  minEffect: number;
}) {
  if (delta === null || !deltaCi) {
    return <span className="muted">—</span>;
  }

  const maxAbs = Math.max(
    minEffect * 2,
    Math.abs(deltaCi[0]),
    Math.abs(deltaCi[1]),
    Math.abs(delta),
    0.1
  );
  const toPct = (v: number) => ((v + maxAbs) / (2 * maxAbs)) * 100;

  const bandLeft = toPct(-minEffect);
  const bandWidth = toPct(minEffect) - bandLeft;
  const zeroLeft = toPct(0);
  const ciLeft = Math.max(0, Math.min(100, toPct(deltaCi[0])));
  const ciRight = Math.max(0, Math.min(100, toPct(deltaCi[1])));
  const ciWidth = Math.max(2, ciRight - ciLeft);
  const dotLeft = Math.max(0, Math.min(100, toPct(delta)));

  return (
    <div
      className="ci-bar"
      aria-label={`Delta ${formatDelta(delta)}, interval ${formatCi(deltaCi)}`}
      title={`delta: ${formatDelta(delta)} CI: ${formatCi(deltaCi)} (±${(
        minEffect * 100
      ).toFixed(1)}%)`}
    >
      <div
        className="ci-band"
        style={{ left: `${bandLeft}%`, width: `${bandWidth}%` }}
      />
      <div className="ci-zero" style={{ left: `${zeroLeft}%` }} />
      <div
        className="ci-range"
        style={{ left: `${ciLeft}%`, width: `${ciWidth}%` }}
      />
      <div className="ci-dot" style={{ left: `${dotLeft}%` }} />
    </div>
  );
}

function VerdictBadge({ verdict }: { verdict: ComparisonVerdict }) {
  return (
    <span className={`badge verdict-badge-${verdict}`}>{verdict}</span>
  );
}

export function ComparePage({ client }: ComparePageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [comparisons, setComparisons] = useState<ComparisonListItem[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [selected, setSelected] = useState<ComparisonReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      setError(
        err instanceof Error ? err.message : "Failed to load comparisons"
      );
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
      setError(
        err instanceof Error ? err.message : "Failed to create comparison"
      );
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
      setError(
        err instanceof Error ? err.message : "Failed to load comparison"
      );
    }
  }

  const allFlakyCases = useMemo(() => {
    if (!selected) return [];
    const set = new Set<string>();
    for (const metric of Object.values(selected.metrics)) {
      for (const tc of metric.flaky_cases) {
        set.add(tc);
      }
    }
    return Array.from(set).sort();
  }, [selected]);

  const metricRows = useMemo((): Array<[string, ComparisonMetric]> => {
    if (!selected) return [];
    return Object.entries(selected.metrics);
  }, [selected]);

  return (
    <section className="panel" aria-labelledby="compare-heading">
      <div className="panel-header">
        <h2 id="compare-heading">Compare</h2>
      </div>

      {loading && <div className="state-box">Loading comparisons…</div>}

      {error && (
        <div className="state-box state-error" role="alert">
          Error: {error}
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

          {selected && (
            <div className="compare-report" data-testid="comparison-report">
              <div
                className={`verdict-banner verdict-banner-${selected.verdict}`}
                role="status"
                data-testid="verdict-banner"
              >
                <div className="verdict-banner-head">
                  <strong>Verdict: {selected.verdict}</strong>
                  <span className="mono">
                    {selected.cases_compared} cases compared • min_effect ±
                    {(selected.min_effect * 100).toFixed(1)}% • confidence{" "}
                    {(selected.confidence * 100).toFixed(1)}%
                  </span>
                </div>
                {selected.verdict === "inconclusive" && (
                  <p className="verdict-explain" data-testid="inconclusive-explain">
                    {explainInconclusive(selected)}
                  </p>
                )}
              </div>

              {selected.warnings.length > 0 && (
                <div className="warnings-box" data-testid="comparison-warnings">
                  <strong>Warnings</strong>
                  <ul>
                    {selected.warnings.map((w, idx) => (
                      <li key={`${idx}-${w}`}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="meta-notes">
                <p data-testid="excluded-errors-note">
                  <strong>Excluded errors:</strong> baseline{" "}
                  {selected.excluded.baseline.config_error} config_error /{" "}
                  {selected.excluded.baseline.infra_error} infra_error; candidate{" "}
                  {selected.excluded.candidate.config_error} config_error /{" "}
                  {selected.excluded.candidate.infra_error} infra_error.
                </p>
                <p data-testid="unjudged-compare-note">
                  <strong>Unjudged:</strong> baseline{" "}
                  {selected.unjudged.baseline}, candidate{" "}
                  {selected.unjudged.candidate}.
                </p>
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th>Cases</th>
                      <th>Baseline (Wilson CI)</th>
                      <th>Candidate (Wilson CI)</th>
                      <th>Delta</th>
                      <th>Interval (±min_effect)</th>
                      <th>Verdict</th>
                    </tr>
                  </thead>
                  <tbody>
                    {metricRows.map(([name, m]) => (
                      <tr key={name} data-testid={`compare-metric-${name}`}>
                        <td className="mono">
                          {name}
                          {m.cases_scored < 10 && (
                            <span
                              className="flag-low-n"
                              data-testid={`low-n-${name}`}
                            >
                              {" "}
                              (&lt;10 cases)
                            </span>
                          )}
                          {m.note && (
                            <div className="muted small-note">{m.note}</div>
                          )}
                        </td>
                        <td className="mono">{m.cases_scored}</td>
                        <td className="mono">
                          {m.baseline
                            ? `${formatPct(m.baseline.pass_rate)} ${formatCi(
                                m.baseline.ci
                              )}`
                            : "—"}
                        </td>
                        <td className="mono">
                          {m.candidate
                            ? `${formatPct(m.candidate.pass_rate)} ${formatCi(
                                m.candidate.ci
                              )}`
                            : "—"}
                        </td>
                        <td className="mono">{formatDelta(m.delta)}</td>
                        <td>
                          <IntervalBar
                            delta={m.delta}
                            deltaCi={m.delta_ci}
                            minEffect={selected.min_effect}
                          />
                        </td>
                        <td>
                          <VerdictBadge verdict={m.verdict} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="compare-section">
                <h3>Flaky cases</h3>
                {allFlakyCases.length === 0 ? (
                  <p className="muted">No flaky cases detected.</p>
                ) : (
                  <ul className="flaky-list" data-testid="flaky-cases-list">
                    {allFlakyCases.map((tc) => (
                      <li key={tc} className="mono">
                        {tc}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="compare-section" data-testid="latency-section">
                <h3>
                  Latency{" "}
                  <span className="muted small-note">
                    (informational only, not part of the verdict)
                  </span>
                </h3>
                {!selected.latency_ms ? (
                  <p className="muted">No latency data available.</p>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Statistic ({selected.latency_ms.cases} cases)</th>
                          <th>Baseline (ms)</th>
                          <th>Candidate (ms)</th>
                          <th>Delta (ms)</th>
                          <th>CI (ms)</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td>Median</td>
                          <td className="mono">
                            {selected.latency_ms.median.baseline_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            {selected.latency_ms.median.candidate_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            {selected.latency_ms.median.delta_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            [
                            {selected.latency_ms.median.delta_ci_ms[0].toFixed(
                              1
                            )}
                            ,{" "}
                            {selected.latency_ms.median.delta_ci_ms[1].toFixed(
                              1
                            )}
                            ]
                          </td>
                        </tr>
                        <tr>
                          <td>p95</td>
                          <td className="mono">
                            {selected.latency_ms.p95.baseline_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            {selected.latency_ms.p95.candidate_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            {selected.latency_ms.p95.delta_ms.toFixed(1)}
                          </td>
                          <td className="mono">
                            [{selected.latency_ms.p95.delta_ci_ms[0].toFixed(1)}
                            ,{" "}
                            {selected.latency_ms.p95.delta_ci_ms[1].toFixed(1)}]
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
