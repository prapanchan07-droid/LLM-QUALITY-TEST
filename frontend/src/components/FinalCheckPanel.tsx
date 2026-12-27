import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  AppVersionItem,
  FinalCheckDetail,
  FinalCheckOverview,
  formatApiError,
} from "../api";
import { formatLocalTime, shortId } from "../utils/format";

interface FinalCheckPanelProps {
  client: ApiClient;
  appId: string;
  suiteId: string;
  heldOutHint: number;
}

function heldOutByLabel(heldOutBy: string | null | undefined): string {
  if (heldOutBy === "topic") return "hidden topics";
  if (heldOutBy === "wording") return "hidden wordings of visible topics";
  return heldOutBy ?? "unknown";
}

function verdictBadgeClass(
  verdict: FinalCheckDetail["verdict"]
): string {
  if (verdict === "pass") return "badge-completed";
  if (verdict === "block") return "badge-failed";
  if (verdict === "too few to judge") return "badge-incomplete";
  return "badge-pending";
}

export function FinalCheckPanel({
  client,
  appId,
  suiteId,
  heldOutHint,
}: FinalCheckPanelProps) {
  const [overview, setOverview] = useState<FinalCheckOverview | null>(null);
  const [versions, setVersions] = useState<AppVersionItem[]>([]);
  const [versionId, setVersionId] = useState("");
  const [baselineCheckId, setBaselineCheckId] = useState("");
  const [repeats, setRepeats] = useState(3);
  const [activeCheck, setActiveCheck] = useState<FinalCheckDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, verList] = await Promise.all([
        typeof client.listFinalChecks === "function"
          ? client.listFinalChecks(suiteId)
          : Promise.resolve(null),
        typeof client.listAppVersions === "function" && appId
          ? client.listAppVersions(appId)
          : Promise.resolve([]),
      ]);
      setOverview(ov);
      setVersions(verList);
      if (verList.length > 0) {
        setVersionId((prev) =>
          verList.some((v) => v.id === prev) ? prev : verList[0].id
        );
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load final checks"));
    } finally {
      setLoading(false);
    }
  }, [client, appId, suiteId]);

  useEffect(() => {
    setActiveCheck(null);
    setBaselineCheckId("");
    loadData();
  }, [loadData]);

  async function handleRunFinalCheck() {
    if (!versionId) {
      setError("Choose an app version first.");
      return;
    }
    setRunning(true);
    setError(null);
    try {
      const detail = await client.runFinalCheck(suiteId, {
        app_version_id: versionId,
        baseline_check_id: baselineCheckId || undefined,
        repeats,
      });
      setActiveCheck(detail);
      if (typeof client.listFinalChecks === "function") {
        const refreshed = await client.listFinalChecks(suiteId);
        setOverview(refreshed);
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to run final check"));
    } finally {
      setRunning(false);
    }
  }

  async function handleOpenCheck(checkId: string) {
    setError(null);
    try {
      const detail = await client.getFinalCheck(suiteId, checkId);
      setActiveCheck(detail);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load final check"));
    }
  }

  const heldOutCount = overview?.held_out ?? heldOutHint;
  const heldOutBy = overview?.held_out_by ?? null;
  const finishedChecks = (overview?.checks ?? []).filter(
    (c) => c.status === "done"
  );

  return (
    <div
      className="summary-card"
      data-testid="final-check-panel"
      style={{ marginBottom: "1rem" }}
    >
      <div className="panel-header" style={{ marginBottom: "0.5rem" }}>
        <div>
          <h3 style={{ margin: 0 }}>
            Final check ({heldOutCount} held-out questions)
          </h3>
          {overview && (
            <p className="muted small-note" style={{ margin: "0.25rem 0 0" }}>
              Selection method:{" "}
              <strong>{heldOutByLabel(heldOutBy)}</strong> (
              {overview.topics} topic{overview.topics === 1 ? "" : "s"}).
              {heldOutBy === "wording" && (
                <>
                  {" "}
                  The topics themselves stay visible in other wordings.
                </>
              )}
            </p>
          )}
        </div>
      </div>

      {loading ? (
        <p className="muted small-note">Loading final checks…</p>
      ) : (
        <>
          <div className="controls">
            <label className="control-label">
              <span>App version</span>
              <select
                aria-label="Final check version"
                value={versionId}
                onChange={(e) => setVersionId(e.target.value)}
              >
                {versions.length === 0 ? (
                  <option value="">No versions yet</option>
                ) : (
                  versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label} ({shortId(v.id)})
                    </option>
                  ))
                )}
              </select>
            </label>

            <label className="control-label">
              <span>Baseline check (optional)</span>
              <select
                aria-label="Baseline check"
                value={baselineCheckId}
                onChange={(e) => setBaselineCheckId(e.target.value)}
              >
                <option value="">None (save as baseline)</option>
                {finishedChecks.map((c) => (
                  <option key={c.id} value={c.id}>
                    {shortId(c.id)} — {formatLocalTime(c.created_at)}
                  </option>
                ))}
              </select>
            </label>

            <label className="control-label">
              <span>Repeats (1–5)</span>
              <select
                aria-label="Final check repeats"
                value={repeats}
                onChange={(e) => setRepeats(Number(e.target.value))}
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              className="btn-primary compare-btn"
              disabled={running || !versionId}
              onClick={handleRunFinalCheck}
            >
              {running ? "Running…" : "Run final check"}
            </button>
          </div>

          {error && (
            <div className="state-box state-error" role="alert">
              {error}
            </div>
          )}

          {activeCheck && (
            <div
              className={`state-box ${
                activeCheck.verdict === "block"
                  ? "state-error"
                  : activeCheck.verdict === "too few to judge"
                  ? "warnings-box"
                  : "state-info"
              }`}
              role="status"
              data-testid="final-check-result"
              style={{ textAlign: "left", marginTop: "0.75rem" }}
            >
              <div className="controls" style={{ marginBottom: "0.35rem" }}>
                <strong>Status: {activeCheck.status}</strong>
                {activeCheck.verdict && (
                  <span
                    className={`badge ${verdictBadgeClass(
                      activeCheck.verdict
                    )}`}
                    data-testid="final-check-verdict"
                  >
                    {activeCheck.verdict}
                  </span>
                )}
              </div>
              {activeCheck.note && <p style={{ margin: 0 }}>{activeCheck.note}</p>}
              {activeCheck.verdict === "too few to judge" && (
                <p
                  className="small-note"
                  data-testid="too-few-note"
                  style={{ margin: "0.35rem 0 0" }}
                >
                  This is not a failure — there are too few held-out questions
                  or topics to give a pass or block verdict.
                </p>
              )}
              {activeCheck.counts?.candidate && (
                <p
                  className="mono small-note"
                  style={{ margin: "0.35rem 0 0" }}
                >
                  Candidate: {activeCheck.counts.candidate.passed} passed,{" "}
                  {activeCheck.counts.candidate.failed} failed,{" "}
                  {activeCheck.counts.candidate.not_scored} not scored (of{" "}
                  {activeCheck.counts.candidate.attempts} attempts)
                  {activeCheck.counts.baseline && (
                    <>
                      {" "}
                      • Baseline: {activeCheck.counts.baseline.passed} passed,{" "}
                      {activeCheck.counts.baseline.failed} failed,{" "}
                      {activeCheck.counts.baseline.not_scored} not scored (of{" "}
                      {activeCheck.counts.baseline.attempts} attempts)
                    </>
                  )}
                </p>
              )}
            </div>
          )}

          {(overview?.checks ?? []).length > 0 && (
            <div style={{ marginTop: "0.75rem" }}>
              <strong className="small-note">Past final checks</strong>
              <ul className="flaky-list" style={{ marginTop: "0.25rem" }}>
                {(overview?.checks ?? []).map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      className="link-btn mono"
                      onClick={() => handleOpenCheck(c.id)}
                    >
                      {shortId(c.id)}
                    </button>{" "}
                    — {c.status} ({formatLocalTime(c.created_at)})
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}
