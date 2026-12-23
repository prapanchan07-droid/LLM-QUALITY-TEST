import { Fragment, useEffect, useMemo, useState } from "react";
import { ApiClient, Run, RunResult } from "../api";
import { StatusBadge } from "./StatusBadge";

interface RunDetailPageProps {
  client: ApiClient;
  runId: string;
  onBack: () => void;
}

type ErrorFilter = "all" | "errors" | "ok";

export function RunDetailPage({ client, runId, onBack }: RunDetailPageProps) {
  const [run, setRun] = useState<Run | null>(null);
  const [results, setResults] = useState<RunResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [errorFilter, setErrorFilter] = useState<ErrorFilter>("all");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([client.getRun(runId), client.getRunResults(runId)])
      .then(([runData, resultData]) => {
        if (active) {
          setRun(runData);
          setResults(resultData);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load run details"
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [client, runId]);

  const filteredResults = useMemo(() => {
    const query = search.trim().toLowerCase();
    return results.filter((item) => {
      if (errorFilter === "errors" && !item.error) return false;
      if (errorFilter === "ok" && item.error) return false;
      if (!query) return true;
      return (
        item.test_case_id.toLowerCase().includes(query) ||
        item.response.text.toLowerCase().includes(query) ||
        (item.error && item.error.toLowerCase().includes(query))
      );
    });
  }, [results, search, errorFilter]);

  function toggleRow(id: string) {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  return (
    <section className="panel" aria-labelledby="run-detail-heading">
      <div className="panel-header">
        <div>
          <button type="button" className="btn-secondary" onClick={onBack}>
            ← Back to Runs
          </button>
          <h2 id="run-detail-heading" className="detail-title">
            Run {runId}
          </h2>
        </div>
        {run && (
          <div className="summary-strip">
            <StatusBadge status={run.status} />
            <span>Total: {run.counts.total}</span>
            <span>Completed: {run.counts.completed}</span>
            <span className={run.counts.errors > 0 ? "text-error" : ""}>
              Errors: {run.counts.errors}
            </span>
          </div>
        )}
      </div>

      {loading && <div className="state-box">Loading run details…</div>}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          Error loading run: {error}
        </div>
      )}

      {!loading && !error && (
        <>
          <div className="controls">
            <label className="control-label">
              <span>Search</span>
              <input
                type="search"
                placeholder="Filter by test case, reply, or error…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Filter</span>
              <select
                aria-label="Error filter"
                value={errorFilter}
                onChange={(e) => setErrorFilter(e.target.value as ErrorFilter)}
              >
                <option value="all">All results</option>
                <option value="errors">Errors only</option>
                <option value="ok">Without errors</option>
              </select>
            </label>
          </div>

          {filteredResults.length === 0 ? (
            <div className="state-box">No matching results.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Test Case</th>
                    <th>Repeat</th>
                    <th>Latency (ms)</th>
                    <th>Status</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredResults.map((res) => {
                    const isExpanded = Boolean(expandedIds[res.id]);
                    return (
                      <Fragment key={res.id}>
                        <tr className={res.error ? "row-error" : ""}>
                          <td className="mono">{res.test_case_id}</td>
                          <td>{res.repeat_index}</td>
                          <td className="mono">{res.latency_ms}</td>
                          <td>
                            {res.error ? (
                              <span className="badge badge-failed">
                                error
                              </span>
                            ) : (
                              <span className="badge badge-completed">ok</span>
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="link-btn"
                              aria-expanded={isExpanded}
                              onClick={() => toggleRow(res.id)}
                            >
                              {isExpanded ? "Hide details" : "Show details"}
                            </button>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr className="detail-row">
                            <td colSpan={5}>
                              <div className="detail-grid">
                                {res.error && (
                                  <div className="detail-block">
                                    <strong>Error</strong>
                                    <p className="text-error">{res.error}</p>
                                  </div>
                                )}
                                <div className="detail-block">
                                  <strong>Reply</strong>
                                  <p>{res.response.text || "(empty reply)"}</p>
                                </div>
                                <div className="detail-block">
                                  <strong>Debug JSON</strong>
                                  <pre className="json-block">
                                    {JSON.stringify(res.response.debug, null, 2)}
                                  </pre>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
