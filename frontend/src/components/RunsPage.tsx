import { useEffect, useState } from "react";
import { ApiClient, Run, formatApiError } from "../api";
import { StatusBadge } from "./StatusBadge";

interface RunsPageProps {
  client: ApiClient;
  onSelectRun: (runId: string) => void;
}

const POLL_INTERVAL_MS = 5000;

function formatDate(value: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime())
    ? value
    : d.toISOString().replace("T", " ").slice(0, 19);
}

export function RunsPage({ client, onSelectRun }: RunsPageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    client
      .listRuns()
      .then((data) => {
        if (active) setRuns(data);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(formatApiError(err, "Failed to load runs"));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [client]);

  const hasActiveRun = runs.some(
    (r) => r.status === "pending" || r.status === "running"
  );

  useEffect(() => {
    if (!hasActiveRun) return;
    let active = true;
    const timer = window.setInterval(() => {
      client
        .listRuns()
        .then((data) => {
          if (active) setRuns(data);
        })
        .catch(() => {
          // Keep current list on transient poll error.
        });
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [client, hasActiveRun]);

  return (
    <section className="panel" aria-labelledby="runs-heading">
      <div className="panel-header">
        <h2 id="runs-heading">Runs</h2>
      </div>

      {loading && <div className="state-box">Loading runs…</div>}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          {error === "Enter the admin key"
            ? error
            : `Error loading runs: ${error}`}
        </div>
      )}

      {!loading && !error && runs.length === 0 && (
        <div className="state-box">No runs yet.</div>
      )}

      {!loading && !error && runs.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Status</th>
                <th>App Version</th>
                <th>Suite</th>
                <th>Model</th>
                <th>Results</th>
                <th>Errors</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td>
                    <button
                      type="button"
                      className="link-btn mono"
                      onClick={() => onSelectRun(run.id)}
                    >
                      {run.id}
                    </button>
                  </td>
                  <td>
                    <div className="status-cell">
                      <StatusBadge status={run.status} />
                      {run.incomplete && (
                        <span
                          className="badge badge-incomplete"
                          data-testid={`incomplete-badge-${run.id}`}
                        >
                          incomplete
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="mono">{run.app_version_id}</td>
                  <td className="mono">{run.suite_id}</td>
                  <td className="mono">{run.model ?? "—"}</td>
                  <td>
                    {run.counts.results}
                    {typeof run.expected_results === "number" &&
                      run.incomplete && (
                        <span className="muted small-note">
                          {" "}
                          / {run.expected_results} expected
                        </span>
                      )}
                  </td>
                  <td className={run.counts.errors > 0 ? "text-error" : ""}>
                    {run.counts.errors}
                  </td>
                  <td className="mono">{formatDate(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
