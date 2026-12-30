import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  AppListItem,
  AppVersionItem,
  EstimateResponse,
  Run,
  SuiteListItem,
  formatApiError,
} from "../api";
import {
  formatLocalTime,
  formatNameWithId,
  pickDefaultAppId,
  shortId,
} from "../utils/format";
import { formatSuiteLabel } from "./CasesPage";
import { ImportRecordingPanel } from "./ImportRecordingPanel";
import { StatusBadge } from "./StatusBadge";

interface RunsPageProps {
  client: ApiClient;
  onSelectRun: (runId: string) => void;
}

const POLL_INTERVAL_MS = 5000;

export function RunsPage({ client, onSelectRun }: RunsPageProps) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [versions, setVersions] = useState<AppVersionItem[]>([]);
  const [suites, setSuites] = useState<SuiteListItem[]>([]);
  // The app the two lists above belong to; empty while loading or after a failure.
  const [listsFor, setListsFor] = useState("");
  const [listsError, setListsError] = useState<string | null>(null);
  const [listsTick, setListsTick] = useState(0);
  const [selectedAppId, setSelectedAppId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [selectedSuiteId, setSelectedSuiteId] = useState("");
  const [repeats, setRepeats] = useState(3);
  const [runModel, setRunModel] = useState("");
  const [runPromptVersion, setRunPromptVersion] = useState("");
  const [estimate, setEstimate] = useState<EstimateResponse | null>(null);
  const [showNewVersion, setShowNewVersion] = useState(false);
  const [newVersionLabel, setNewVersionLabel] = useState("");
  const [newVersionNotes, setNewVersionNotes] = useState("");
  const [creatingVersion, setCreatingVersion] = useState(false);
  const [versionError, setVersionError] = useState<string | null>(null);
  const [versionMessage, setVersionMessage] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startMessage, setStartMessage] = useState<string | null>(null);
  // Apart from `error`, which means the list could not be read and replaces it.
  const [startError, setStartError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);
  const [runSearch, setRunSearch] = useState("");
  const [visibleRuns, setVisibleRuns] = useState(10);

  const loadRunsAndApps = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [runData, appData] = await Promise.all([
        client.listRuns(),
        client.listApps(),
      ]);
      setRuns(runData);
      setApps(appData);
      if (appData.length > 0) {
        const defaultId = await pickDefaultAppId(client, appData);
        setSelectedAppId((prev) =>
          appData.some((a) => a.id === prev) ? prev : defaultId
        );
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load runs"));
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    loadRunsAndApps();
  }, [loadRunsAndApps, retryTick]);

  useEffect(() => {
    setListsFor("");
    setListsError(null);
    if (!selectedAppId) {
      setVersions([]);
      setSuites([]);
      setSelectedVersionId("");
      setSelectedSuiteId("");
      return;
    }
    let active = true;
    Promise.all([
      client.listAppVersions(selectedAppId),
      client.listAppSuites(selectedAppId),
    ])
      .then(([vList, sList]) => {
        if (!active) return;
        setVersions(vList);
        setSuites(sList);
        setSelectedVersionId((prev) =>
          vList.some((v) => v.id === prev) ? prev : vList[0]?.id ?? ""
        );
        setSelectedSuiteId((prev) =>
          sList.some((s) => s.id === prev) ? prev : sList[0]?.id ?? ""
        );
        setListsFor(selectedAppId);
      })
      .catch((err: unknown) => {
        if (!active) return;
        // Not the last app's lists: they are not this app's.
        setVersions([]);
        setSuites([]);
        setListsError(formatApiError(err, "Failed to load versions and suites"));
      });
    return () => {
      active = false;
    };
  }, [client, selectedAppId, listsTick]);

  const listsReady = selectedAppId !== "" && listsFor === selectedAppId;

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

  useEffect(() => {
    if (!selectedSuiteId || repeats < 1) {
      setEstimate(null);
      return;
    }
    let active = true;
    client
      .getEstimate({ suite_id: selectedSuiteId, repeats })
      .then((est) => {
        if (active) setEstimate(est);
      })
      .catch(() => {
        if (active) setEstimate(null);
      });
    return () => {
      active = false;
    };
  }, [client, selectedSuiteId, repeats]);

  async function handleCreateVersion() {
    const label = newVersionLabel.trim();
    if (!selectedAppId || !label) {
      setVersionError("Enter a version label.");
      return;
    }
    setCreatingVersion(true);
    setVersionError(null);
    setVersionMessage(null);
    try {
      const created = await client.createAppVersion(selectedAppId, {
        label,
        notes: newVersionNotes.trim() || null,
      });
      try {
        setVersions(await client.listAppVersions(selectedAppId));
      } catch (err: unknown) {
        // The version exists; only reading the list again failed.
        setVersions([]);
        setListsFor("");
        setListsError(formatApiError(err, "Failed to load versions and suites"));
      }
      setSelectedVersionId(created.id);
      setNewVersionLabel("");
      setNewVersionNotes("");
      setShowNewVersion(false);
      setVersionMessage(`Created version "${label}".`);
    } catch (err: unknown) {
      setVersionError(formatApiError(err, "Failed to create version"));
    } finally {
      setCreatingVersion(false);
    }
  }

  async function handleStartRun() {
    if (!listsReady || !selectedVersionId || !selectedSuiteId) return;
    setStarting(true);
    setStartMessage(null);
    setStartError(null);
    setError(null);
    try {
      const config: Record<string, unknown> = {};
      if (runModel.trim()) config.model = runModel.trim();
      if (runPromptVersion.trim()) {
        config.prompt_version = runPromptVersion.trim();
      }
      const created = await client.createRun({
        app_version_id: selectedVersionId,
        suite_id: selectedSuiteId,
        repeats,
        ...(Object.keys(config).length > 0 ? { config } : {}),
      });
      setStartMessage(`Started run ${created.id} (${created.status}).`);
    } catch (err: unknown) {
      setStartError(formatApiError(err, "Failed to start run"));
      setStarting(false);
      return;
    }
    try {
      setRuns(await client.listRuns());
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load runs"));
    } finally {
      setStarting(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="runs-heading">
      <div className="panel-header">
        <div>
          <h2 id="runs-heading">Runs</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Start a run for a version and suite (or
            import recorded answers), then click a finished run to score it and
            read its <strong>Quality report</strong>.
          </p>
          <p className="legend-note" data-testid="completed-explanation">
            Note: <strong>completed</strong> means the run finished executing —
            not that all tests passed. Open a run to check its pass rates.
          </p>
        </div>
      </div>

      {!loading && apps.length > 0 && (
        <div className="controls compare-controls" data-testid="new-run-bar">
          <label className="control-label">
            <span>App</span>
            <select
              aria-label="Run app"
              value={selectedAppId}
              onChange={(e) => setSelectedAppId(e.target.value)}
            >
              {apps.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
          <label className="control-label">
            <span>Version</span>
            <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
              <select
                aria-label="Run version"
                value={selectedVersionId}
                onChange={(e) => setSelectedVersionId(e.target.value)}
              >
                {versions.length === 0 && (
                  <option value="">{listsReady ? "No versions" : "Not loaded"}</option>
                )}
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn-secondary"
                style={{ whiteSpace: "nowrap" }}
                disabled={!selectedAppId}
                onClick={() => {
                  setShowNewVersion((v) => !v);
                  setVersionError(null);
                }}
              >
                {showNewVersion ? "Cancel" : "New version"}
              </button>
            </div>
          </label>
          <label className="control-label">
            <span>Suite</span>
            <select
              aria-label="Run suite"
              value={selectedSuiteId}
              onChange={(e) => setSelectedSuiteId(e.target.value)}
            >
              {suites.length === 0 && (
                <option value="">{listsReady ? "No suites" : "Not loaded"}</option>
              )}
              {suites.map((s) => (
                <option key={s.id} value={s.id}>
                  {formatSuiteLabel(s)}
                </option>
              ))}
            </select>
          </label>
          <label className="control-label">
            <span>Repeats</span>
            <div style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}>
              <input
                type="number"
                aria-label="Repeats"
                min={1}
                max={20}
                value={repeats}
                onChange={(e) =>
                  setRepeats(Math.max(1, Number(e.target.value) || 1))
                }
                style={{ width: "4.5rem" }}
              />
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setRepeats(3)}
              >
                3
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setRepeats(5)}
              >
                5
              </button>
            </div>
            <span className="muted small-note">
              3 recommended (default). 5 sends more messages.
            </span>
          </label>
          <label className="control-label">
            <span>Model (optional)</span>
            <input
              type="text"
              aria-label="Run model"
              placeholder="e.g. gpt-4o-mini"
              value={runModel}
              onChange={(e) => setRunModel(e.target.value)}
            />
          </label>
          <label className="control-label">
            <span>Prompt version (optional)</span>
            <input
              type="text"
              aria-label="Run prompt version"
              placeholder="e.g. v2-concise"
              value={runPromptVersion}
              onChange={(e) => setRunPromptVersion(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="btn-primary compare-btn"
            disabled={!listsReady || !selectedVersionId || !selectedSuiteId || starting}
            onClick={handleStartRun}
          >
            {starting ? "Starting…" : "Start run"}
          </button>
          {!starting && listsReady && (!selectedVersionId || !selectedSuiteId) && (
            <span className="muted small-note">
              {!selectedVersionId && !selectedSuiteId
                ? "Create a version and make a suite first."
                : !selectedVersionId
                ? "Create a version first."
                : "Make a suite first."}
            </span>
          )}
        </div>
      )}

      {!loading && showNewVersion && selectedAppId && (
        <div
          className="summary-card"
          data-testid="new-version-form"
          style={{ marginBottom: "0.75rem" }}
        >
          <div className="controls">
            <label className="control-label">
              <span>New version label</span>
              <input
                type="text"
                aria-label="New version label"
                placeholder="v1-baseline"
                value={newVersionLabel}
                onChange={(e) => setNewVersionLabel(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Notes (optional)</span>
              <input
                type="text"
                aria-label="New version notes"
                placeholder="Initial healthy run"
                value={newVersionNotes}
                onChange={(e) => setNewVersionNotes(e.target.value)}
              />
            </label>
            <button
              type="button"
              className="btn-primary compare-btn"
              disabled={creatingVersion || !newVersionLabel.trim()}
              onClick={handleCreateVersion}
            >
              {creatingVersion ? "Creating…" : "Create version"}
            </button>
          </div>
          {versionError && (
            <div className="state-box state-error" role="alert">
              {versionError}
            </div>
          )}
        </div>
      )}

      {!loading && listsError && (
        <div className="state-box state-error" role="alert">
          <span>
            {listsError === "Enter the admin key"
              ? listsError
              : `Could not load versions and suites: ${listsError}`}
          </span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setListsTick((t) => t + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {versionMessage && (
        <div className="state-box state-info" role="status">
          {versionMessage}
        </div>
      )}

      {!loading && estimate && (
        <div
          className={`state-box ${
            estimate.fits_today ? "state-info" : "state-error"
          }`}
          role="status"
          data-testid="run-estimate"
          style={{ marginBottom: "0.75rem" }}
        >
          Will send up to <strong>{estimate.messages}</strong> message(s)
          {estimate.left_today !== null ? (
            <>
              {" "}
              • <strong>{estimate.left_today}</strong> left today (limit{" "}
              {estimate.daily_limit})
            </>
          ) : (
            " • no daily limit"
          )}
          {estimate.minutes_at_least !== null && (
            <> • at least {estimate.minutes_at_least} min</>
          )}
          {!estimate.fits_today && (
            <strong> — Warning: this run does not fit in today&apos;s limit and will stop incomplete.</strong>
          )}
        </div>
      )}

      {!loading && selectedAppId && (
        apps.find((a) => a.id === selectedAppId)?.archived_at ? (
          <div
            className="state-box state-info small-note"
            role="status"
            data-testid="archived-import-hidden"
          >
            This app is archived. Restore it on the Apps page before importing recorded answers.
          </div>
        ) : (
          <ImportRecordingPanel
            client={client}
            appId={selectedAppId}
            suites={suites}
            onImported={async () => {
              const refreshed = await client.listRuns();
              setRuns(refreshed);
            }}
          />
        )
      )}

      {startMessage && (
        <div className="state-box state-info" role="status">
          {startMessage}
        </div>
      )}

      {startError && (
        <div className="state-box state-error" role="alert">
          {startError === "Enter the admin key"
            ? startError
            : `Could not start the run: ${startError}`}
        </div>
      )}

      {loading && (
        <div className="state-box" role="status">
          Loading runs…
        </div>
      )}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          <span>
            {error === "Enter the admin key"
              ? error
              : `Error loading runs: ${error}`}
          </span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setRetryTick((t) => t + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && runs.length === 0 && (
        <div className="state-box">
          No runs yet. To start one: add a chatbot on <strong>Apps</strong>,
          confirm facts on <strong>Profile</strong>, make a suite on{" "}
          <strong>Generate suite</strong>, then come back here, create a version
          and click <strong>Start run</strong>.
        </div>
      )}

      {!loading && !error && runs.length > 0 && (() => {
        const q = runSearch.trim().toLowerCase();
        const filteredRuns = q
          ? runs.filter((r) =>
              [
                r.id,
                r.app_name,
                r.version_label,
                r.suite_name,
                r.model,
                r.status,
              ]
                .filter(Boolean)
                .join(" ")
                .toLowerCase()
                .includes(q)
            )
          : runs;
        const shownRuns = filteredRuns.slice(0, visibleRuns);
        return (
        <>
        {runs.length > 5 && (
          <div className="controls" style={{ marginBottom: "0.75rem" }}>
            <label className="control-label" style={{ minWidth: "240px" }}>
              <span>Search runs</span>
              <input
                type="search"
                aria-label="Search runs"
                placeholder="ID, app, version, suite, or model…"
                value={runSearch}
                onChange={(e) => {
                  setRunSearch(e.target.value);
                  setVisibleRuns(10);
                }}
              />
            </label>
          </div>
        )}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Run</th>
                <th>Status</th>
                <th>App / Version</th>
                <th>Suite</th>
                <th>Model</th>
                <th>Results</th>
                <th>Errors</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {shownRuns.map((run) => {
                const versionDisplay = run.version_label
                  ? `${run.app_name ? `${run.app_name} • ` : ""}${
                      run.version_label
                    } (${shortId(run.app_version_id)})`
                  : shortId(run.app_version_id);
                return (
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
                        {Boolean(run.config?.imported) && (
                          <span
                            className="badge badge-incomplete"
                            data-testid={`imported-badge-${run.id}`}
                          >
                            imported
                          </span>
                        )}
                        {run.incomplete && (
                          <span
                            className="badge badge-incomplete"
                            data-testid={`incomplete-badge-${run.id}`}
                          >
                            incomplete
                          </span>
                        )}
                      </div>
                      {run.status === "failed" && (
                        <div
                          className="text-error small-note"
                          data-testid={`run-error-${run.id}`}
                        >
                          {run.error || "No error message recorded."}
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>{versionDisplay}</td>
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>
                      {formatNameWithId(run.suite_name, run.suite_id)}
                    </td>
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
                    <td className="mono">{formatLocalTime(run.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {filteredRuns.length > visibleRuns && (
          <div className="show-more-wrap">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setVisibleRuns((n) => n + 10)}
            >
              Show more ({filteredRuns.length - visibleRuns} more)
            </button>
          </div>
        )}
        {q && filteredRuns.length === 0 && (
          <div className="state-box" role="status">
            No runs match &ldquo;{runSearch}&rdquo;.
          </div>
        )}
        </>
        );
      })()}
    </section>
  );
}
