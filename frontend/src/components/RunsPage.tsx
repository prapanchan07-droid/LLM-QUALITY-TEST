import { useEffect, useState } from "react";
import { ApiClient, Run } from "../api";
import { StatusBadge } from "./StatusBadge";

interface RunsPageProps {
  client: ApiClient;
  onSelectRun: (runId: string) => void;
}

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
          setError(err instanceof Error ? err.message : "Failed to load runs");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [client]);

  return (
    <section className="panel" aria-labelledby="runs-heading">
      <div className="panel-header">
        <h2 id="runs-heading">Runs</h2>
      </div>

      {loading && <div className="state-box">Loading runs…</div>}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          Error loading runs: {error}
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
                    <StatusBadge status={run.status} />
                  </td>
                  <td className="mono">{run.app_version_id}</td>
                  <td className="mono">{run.suite_id}</td>
                  <td className="mono">{run.model ?? "—"}</td>
                  <td>{run.counts.results}</td>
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
