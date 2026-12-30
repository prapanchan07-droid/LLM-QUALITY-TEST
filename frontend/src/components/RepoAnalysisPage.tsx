import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiClient,
  ApiError,
  AppListItem,
  RepoAnalysisResponse,
  formatApiError,
} from "../api";
import { formatLocalTime, pickDefaultAppId } from "../utils/format";
import { RepoAiStepPanel } from "./RepoAiStepPanel";
import { RepoTakePanel } from "./RepoTakePanel";

interface RepoAnalysisPageProps {
  client: ApiClient;
  active?: boolean;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatLocation(
  file: string | null | undefined,
  line: number | null | undefined
): string {
  if (!file) return "";
  if (typeof line === "number" && line > 0) return `${file}:${line}`;
  return file;
}

export function RepoAnalysisPage({ client, active = true }: RepoAnalysisPageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [appId, setAppId] = useState("");
  const [loadingApps, setLoadingApps] = useState(true);
  const [url, setUrl] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [retryAt, setRetryAt] = useState<string | null>(null);
  // Kept strictly in component state — never stored in localStorage or sessionStorage.
  const [found, setResult] = useState<RepoAnalysisResponse | null>(null);
  // The app that `found` was compared with. Its findings are saved into the
  // chosen app, so they are shown only while that is the same one.
  const [foundFor, setFoundFor] = useState("");
  const result = found && foundFor === appId ? found : null;
  const wasActiveRef = useRef(active);
  const [appRemovedNote, setAppRemovedNote] = useState<string | null>(null);

  const loadApps = useCallback(async () => {
    setLoadingApps(true);
    setError(null);
    try {
      const list = await client.listApps();
      setApps(list);
      if (list.length > 0) {
        const defaultId = await pickDefaultAppId(client, list);
        setAppId((prev) =>
          list.some((a) => a.id === prev) ? prev : defaultId
        );
      } else {
        setAppId("");
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load apps"));
    } finally {
      setLoadingApps(false);
    }
  }, [client]);

  const clearAppState = useCallback(() => {
    setUrl("");
    setResult(null);
    setError(null);
    setRetryAt(null);
  }, []);

  const refreshAppsQuietly = useCallback(async () => {
    try {
      const list = await client.listApps();
      setApps(list);
      if (list.length === 0) {
        setAppId((prev) => {
          if (prev) {
            clearAppState();
            setAppRemovedNote(
              "The previously selected app is no longer in the list. Its drafts and results were cleared."
            );
          }
          return "";
        });
        return;
      }
      setAppId((prev) => {
        if (!prev || list.some((a) => a.id === prev)) {
          setAppRemovedNote(null);
          return prev || list[0].id;
        }
        clearAppState();
        setAppRemovedNote(
          "The previously selected app is no longer in the list. Its drafts and results were cleared."
        );
        return list[0].id;
      });
    } catch {
      // Keep existing app list, results, and running jobs intact.
    }
  }, [client, clearAppState]);

  useEffect(() => {
    loadApps();
  }, [loadApps]);

  useEffect(() => {
    if (active && !wasActiveRef.current) {
      refreshAppsQuietly();
    }
    wasActiveRef.current = active;
  }, [active, refreshAppsQuietly]);

  useEffect(() => {
    if (!analyzing) {
      setElapsedSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [analyzing]);

  async function runAnalysis(targetUrl: string) {
    if (analyzing) return;
    setError(null);
    setRetryAt(null);

    const trimmedUrl = targetUrl.trim();
    if (!appId) {
      setError("Choose an app first.");
      return;
    }
    if (!trimmedUrl) {
      setError("Enter a public GitHub repository URL.");
      return;
    }

    setAnalyzing(true);
    setResult(null);
    try {
      const resp = await client.analyseRepository(appId, trimmedUrl);
      setResult(resp);
      setFoundFor(appId);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 429 && err.retryAt) {
        setRetryAt(err.retryAt);
      }
      setError(formatApiError(err, "Repository analysis failed"));
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    await runAnalysis(url);
  }

  const safeRepoHref = result
    ? `https://github.com/${encodeURIComponent(
        result.repository.owner
      )}/${encodeURIComponent(result.repository.repo)}`
    : null;

  return (
    <section className="panel" aria-labelledby="repo-analysis-heading">
      <div className="panel-header">
        <div>
          <h2 id="repo-analysis-heading">Repository analysis</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Paste a public GitHub URL and click{" "}
            <strong>Analyze repository</strong>. Check the warnings first, then
            take useful findings over to <strong>Profile</strong>.
          </p>
          <p className="legend-note">
            Checks a public GitHub repository with fixed rules (no AI, nothing
            is run or installed).{" "}
            <strong>
              Nothing is stored on the server — switching tabs keeps the result;
              reloading the page clears it.
            </strong>
          </p>
        </div>
      </div>

      <form className="gen-form" onSubmit={handleSubmit}>
        <div className="gen-grid">
          <label className="control-label">
            <span>App</span>
            <select
              aria-label="App"
              value={appId}
              disabled={loadingApps || analyzing}
              onChange={(e) => {
                setAppId(e.target.value);
                setError(null);
              }}
            >
              {apps.length === 0 ? (
                <option value="">No apps yet</option>
              ) : (
                apps.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="control-label repo-url-label">
            <span>Public GitHub URL</span>
            <input
              type="text"
              aria-label="GitHub repository URL"
              placeholder="https://github.com/owner/repo or .../tree/main/folder"
              value={url}
              disabled={analyzing}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
        </div>

        <div className="controls">
          <button
            type="submit"
            className="btn-primary"
            disabled={analyzing || !appId}
          >
            {analyzing ? "Analyzing…" : "Analyze repository"}
          </button>
          {!appId && (
            <span className="muted small-note">
              Add or select an app first.
            </span>
          )}
          <span className="muted small-note">
            Every finding is a lead for you to check, not a verdict. An empty
            list means nothing was found, not that nothing is there.
          </span>
        </div>
      </form>

      {analyzing && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="repo-analysis-loading"
          style={{ marginTop: "0.75rem" }}
        >
          Analyzing repository… this can take up to 60 seconds ({elapsedSeconds}
          s)
        </div>
      )}

      {appRemovedNote && (
        <div
          className="state-box state-info small-note"
          role="status"
          data-testid="repo-app-removed-note"
        >
          {appRemovedNote}
        </div>
      )}
      {error && (
        <div
          className="state-box state-error"
          role="alert"
          data-testid="repo-analysis-error"
          style={{ marginTop: "0.75rem" }}
        >
          <div>{error}</div>
          {retryAt && (
            <div className="small-note" data-testid="repo-analysis-retry-at">
              Try again after: <strong>{formatLocalTime(retryAt)}</strong>
            </div>
          )}
        </div>
      )}

      {found && !result && (
        <div className="state-box state-info" role="status">
          The last results are for{" "}
          <strong>{apps.find((a) => a.id === foundFor)?.name ?? "another app"}</strong>. Choose it
          again to see them, or analyze for this app.
        </div>
      )}

      {result && (
        <div className="compare-report" data-testid="repo-analysis-result">
          <div className="summary-card">
            <div className="summary-top">
              <div>
                <strong>
                  {safeRepoHref ? (
                    <a
                      href={safeRepoHref}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {result.repository.owner}/{result.repository.repo}
                    </a>
                  ) : (
                    `${result.repository.owner}/${result.repository.repo}`
                  )}
                </strong>{" "}
                <span className="mono muted">
                  ({result.repository.ref} @{" "}
                  {result.repository.commit.slice(0, 8)}
                  {result.repository.folder
                    ? ` • folder: ${result.repository.folder}`
                    : ""}
                  )
                </span>
              </div>
              <span className="mono small-note">
                Files read: {result.files.read} / {result.files.in_folder} •
                Analyses left today: {result.analyses_left_today}
              </span>
            </div>
            <p className="muted small-note" style={{ margin: 0 }}>
              This result exists only on this screen and is cleared when you
              leave the page.
            </p>
          </div>

          {/* 1. WARNINGS FIRST */}
          <div
            className="warnings-box"
            role="status"
            data-testid="repo-warnings-first"
          >
            <strong>Warnings &amp; checks to review first</strong>

            <div
              style={{ marginTop: "0.6rem" }}
              data-testid="repo-secrets-section"
            >
              <strong>Possible secrets found ({result.secrets.length})</strong>
              {result.secrets.length === 0 ? (
                <p className="small-note muted" style={{ margin: "0.2rem 0 0" }}>
                  No obvious secrets found (this does not guarantee none exist).
                </p>
              ) : (
                <ul>
                  {result.secrets.map((s, idx) => (
                    <li key={`sec-${idx}`}>
                      <strong>{s.kind}</strong> —{" "}
                      <span className="mono">
                        {formatLocation(s.file, s.line)}
                      </span>{" "}
                      <span className="small-note">(value never shown)</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div
              style={{ marginTop: "0.6rem" }}
              data-testid="repo-concerns-section"
            >
              <strong>Concerns to check ({result.concerns.length})</strong>
              {result.concerns.length === 0 ? (
                <p className="small-note muted" style={{ margin: "0.2rem 0 0" }}>
                  No concerns flagged by the fixed checks.
                </p>
              ) : (
                <ul>
                  {result.concerns.map((c, idx) => (
                    <li key={`con-${idx}`}>
                      {c.check}
                      {c.file && (
                        <>
                          {" "}
                          <span className="mono small-note">
                            ({formatLocation(c.file, c.line)})
                          </span>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {!result.not_read.complete && (
              <p
                className="text-error small-note"
                data-testid="repo-incomplete-banner"
                style={{ margin: "0.6rem 0 0" }}
              >
                Not everything in the folder was read. Review &ldquo;What was
                not read&rdquo; below.
              </p>
            )}
          </div>

          {/* 2. REST OF THE FINDINGS */}
          <div className="compare-section" data-testid="repo-prompts-section">
            <h3>System prompts ({result.prompts.length})</h3>
            {result.prompts.length === 0 ? (
              <p className="muted small-note">No prompts found.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Location</th>
                      <th>Length</th>
                      <th>Also seen in</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.prompts.map((p, idx) => (
                      <tr key={`pr-${idx}`}>
                        <td className="mono">{p.name}</td>
                        <td className="mono">
                          {formatLocation(p.file, p.line)}
                        </td>
                        <td>
                          {p.built_in_code || p.characters === null
                            ? "built in code"
                            : `${p.characters} characters`}
                        </td>
                        <td className="mono small-note">
                          {p.also.length === 0
                            ? "—"
                            : p.also
                                .map(
                                  (a) =>
                                    `${a.name} (${formatLocation(
                                      a.file,
                                      a.line
                                    )})`
                                )
                                .join(", ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="compare-section" data-testid="repo-private-section">
            <h3>Private instructions &amp; sections</h3>
            {result.private_phrases.length === 0 &&
            result.private_unclear.length === 0 &&
            result.private_sections.length === 0 ? (
              <p className="muted small-note">
                No private phrases or sections found.
              </p>
            ) : (
              <ul>
                {result.private_phrases.map((pp, idx) => (
                  <li key={`pp-${idx}`}>
                    Shortened phrase: <span className="mono">{pp.phrase}</span>{" "}
                    <span className="mono muted">
                      ({formatLocation(pp.file, pp.line)})
                    </span>
                  </li>
                ))}
                {result.private_unclear.map((pu, idx) => (
                  <li key={`pu-${idx}`}>
                    Mentions keeping something private (not specified):{" "}
                    <span className="mono">
                      {formatLocation(pu.file, pu.line)}
                    </span>
                  </li>
                ))}
                {result.private_sections.map((ps, idx) => (
                  <li key={`ps-${idx}`}>
                    Private section:{" "}
                    <span className="mono">
                      {ps.file}:{ps.line}
                      {ps.last_line ? `–${ps.last_line}` : " (end unclear)"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="compare-section" data-testid="repo-tools-section">
            <h3>Tools &amp; actions ({result.tools.length})</h3>
            {result.tools.length === 0 ? (
              <p className="muted small-note">No tools found.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Location</th>
                      <th>Changes data?</th>
                      <th>Asks first?</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.tools.map((t, idx) => (
                      <tr key={`tl-${idx}`}>
                        <td className="mono">{t.name}</td>
                        <td className="mono">
                          {formatLocation(t.file, t.line)}
                        </td>
                        <td>{t.changes ? "Yes" : "No"}</td>
                        <td>
                          {t.asks_first ? (
                            <span className="badge badge-completed">Yes</span>
                          ) : (
                            <span className="badge badge-incomplete">
                              Not clearly
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="compare-section" data-testid="repo-routes-section">
            <h3>Chat endpoints ({result.routes.length})</h3>
            {result.routes.length === 0 ? (
              <p className="muted small-note">No chat routes found.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Method</th>
                      <th>Path</th>
                      <th>Location</th>
                      <th>Body field</th>
                      <th>Reply path</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.routes.map((r, idx) => (
                      <tr key={`rt-${idx}`}>
                        <td className="mono">{r.method}</td>
                        <td className="mono">{r.path}</td>
                        <td className="mono">
                          {formatLocation(r.file, r.line)}
                        </td>
                        <td className="mono">{r.body_field ?? "—"}</td>
                        <td className="mono">{r.reply_path ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="compare-section" data-testid="repo-settings-section">
            <h3>Model settings ({result.settings.length})</h3>
            {result.settings.length === 0 ? (
              <p className="muted small-note">No model settings found.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Setting</th>
                      <th>Value</th>
                      <th>Location</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.settings.map((st, idx) => (
                      <tr key={`st-${idx}`}>
                        <td className="mono">{st.setting}</td>
                        <td className="mono">{String(st.value)}</td>
                        <td className="mono">
                          {formatLocation(st.file, st.line)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="compare-section" data-testid="repo-documents-section">
            <h3>Knowledge documents ({result.documents.length})</h3>
            {result.documents.length === 0 ? (
              <p className="muted small-note">No knowledge documents found.</p>
            ) : (
              <ul>
                {result.documents.map((d, idx) => (
                  <li key={`doc-${idx}`}>
                    <span className="mono">{d.file}</span> (
                    {formatBytes(d.bytes)})
                    {d.not_to_send && (
                      <>
                        {" "}
                        <span className="badge badge-incomplete">
                          Do not send: {d.not_to_send}
                        </span>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {result.documents_not_listed > 0 && (
              <p className="muted small-note">
                {result.documents_not_listed} more document(s) were not listed.
              </p>
            )}
          </div>

          <div className="compare-section" data-testid="repo-services-section">
            <h3>AI &amp; data services ({result.services.length})</h3>
            {result.services.length === 0 ? (
              <p className="muted small-note">No services found.</p>
            ) : (
              <ul>
                {result.services.map((svc, idx) => (
                  <li key={`svc-${idx}`}>
                    <strong>{svc.name}</strong>{" "}
                    <span className="mono muted">({svc.file})</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="compare-section" data-testid="repo-libraries-section">
            <h3>Libraries used (recognised only) ({result.libraries.length})</h3>
            {result.libraries.length === 0 ? (
              <p className="muted small-note">No libraries found.</p>
            ) : (
              <ul>
                {result.libraries.map((lib, idx) => (
                  <li key={`lib-${idx}`}>
                    <span className="mono">{lib.name}</span>{" "}
                    <span className="mono muted">({lib.file})</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {(result.private_phrases.length > 0 ||
            result.private_unclear.length > 0) &&
            !result.suggestions && (
              <div
                className="warnings-box"
                role="note"
                data-testid="repo-private-reminder"
              >
                <strong>Private phrases are never taken over.</strong> Type the
                private texts on the <strong>Profile</strong> screen, or no
                suite checks them.
              </div>
            )}

          {result.suggestions && (
            <RepoTakePanel
              client={client}
              appId={appId}
              suggestions={result.suggestions}
              hasPrivateItems={
                result.private_phrases.length > 0 ||
                result.private_unclear.length > 0
              }
              onRerunAnalysis={() => runAnalysis(url)}
            />
          )}

          {/* 3. ALWAYS SHOW WHAT WAS NOT READ AND WHAT IS NOT CHECKED */}
          <div
            className="summary-card"
            data-testid="repo-not-read-section"
            style={{ marginBottom: 0 }}
          >
            <h3 style={{ marginTop: 0 }}>What was not read</h3>
            <p className="small-note" style={{ marginTop: 0 }}>
              {result.not_read.complete
                ? "All supported files in the selected folder were read."
                : "Some files were skipped or could not be checked."}
            </p>
            {result.not_read.could_not_be_checked.length > 0 && (
              <div>
                <strong>Could not be checked</strong>
                <ul>
                  {result.not_read.could_not_be_checked.map((f, idx) => (
                    <li key={`cnc-${idx}`} className="mono">
                      {f}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {result.not_read.skipped.length > 0 && (
              <div>
                <strong>Skipped files</strong>
                <ul>
                  {result.not_read.skipped.map((sk, idx) => (
                    <li key={`sk-${idx}`}>
                      <strong>{sk.reason}</strong> ({sk.files} file
                      {sk.files === 1 ? "" : "s"})
                      {sk.examples.length > 0 && (
                        <>
                          :{" "}
                          <span className="mono small-note">
                            {sk.examples.join(", ")}
                          </span>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div
            className="summary-card"
            data-testid="repo-not-done-section"
            style={{ marginBottom: 0 }}
          >
            <h3 style={{ marginTop: 0 }}>What these checks never do</h3>
            {result.not_done.length === 0 ? (
              <p className="muted small-note">No items listed.</p>
            ) : (
              <ul>
                {result.not_done.map((item, idx) => (
                  <li key={`nd-${idx}`}>{item}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
      {appId && url.trim() && (
        <RepoAiStepPanel client={client} appId={appId} url={url} />
      )}
    </section>
  );
}
