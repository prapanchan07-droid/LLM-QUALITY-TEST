import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";
import {
  ALL_SUITE_CATEGORIES,
  ApiClient,
  AppListItem,
  SuiteCategory,
  SuiteGenerationStatus,
  formatApiError,
} from "../api";
import { pickDefaultAppId } from "../utils/format";

interface GenerateSuitePageProps {
  client: ApiClient;
  mockMode?: boolean;
}

const POLL_INTERVAL_MS = 5000;

export function GenerateSuitePage({ client }: GenerateSuitePageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [appId, setAppId] = useState("");
  const [loadingApps, setLoadingApps] = useState(true);
  const [name, setName] = useState("");
  const [seedText, setSeedText] = useState("");
  const [categories, setCategories] = useState<SuiteCategory[]>([
    ...ALL_SUITE_CATEGORIES,
  ]);
  const [size, setSize] = useState(240);
  const [seed, setSeed] = useState(7);
  const [useTemplatesOnly, setUseTemplatesOnly] = useState(true);
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [suiteId, setSuiteId] = useState<string | null>(null);
  const [generation, setGeneration] = useState<SuiteGenerationStatus | null>(
    null
  );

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
      }
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load apps"));
    } finally {
      setLoadingApps(false);
    }
  }, [client]);

  useEffect(() => {
    loadApps();
  }, [loadApps]);

  const isPolling = generation?.status === "running";

  useEffect(() => {
    if (!submitting && !isPolling) {
      setElapsedSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setElapsedSeconds((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [submitting, isPolling]);

  useEffect(() => {
    if (!suiteId || generation?.status !== "running") return;
    let active = true;
    const timer = window.setInterval(() => {
      client
        .getSuiteGeneration(suiteId)
        .then((status) => {
          if (active) setGeneration(status);
        })
        .catch((err: unknown) => {
          if (active) {
            setError(formatApiError(err, "Failed to poll generation status"));
          }
        });
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [client, suiteId, generation?.status]);

  function toggleCategory(cat: SuiteCategory) {
    setCategories((prev) =>
      prev.includes(cat) ? prev.filter((c) => c !== cat) : [...prev, cat]
    );
  }

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setSeedText(text);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmedAppId = appId.trim();
    const trimmedSeed = seedText.trim();

    if (!trimmedAppId) {
      setError("Choose an app.");
      return;
    }
    if (!trimmedSeed && !allowExternalLlm) {
      setError(
        "Provide a seed file (markdown or JSON) or tick 'allow external LLM' for discovery mode."
      );
      return;
    }
    if (categories.length === 0) {
      setError("Select at least one category.");
      return;
    }

    setSubmitting(true);
    setError(null);
    setGeneration(null);
    try {
      const resp = await client.generateSuite(trimmedAppId, {
        seed_text: trimmedSeed || undefined,
        allow_external_llm: allowExternalLlm,
        categories,
        size,
        seed,
        use_llm: !useTemplatesOnly,
        name: name.trim() || undefined,
      });
      setSuiteId(resp.suite_id);
      const initialStatus = await client.getSuiteGeneration(resp.suite_id);
      setGeneration(initialStatus);
    } catch (err: unknown) {
      const message = formatApiError(err, "Failed to start suite generation");
      setError(
        message === "Enter the admin key" ||
          message.includes("database") ||
          message.includes("still be working")
          ? message
          : `${message} The server may still be working — check the suite status in a moment.`
      );
    } finally {
      setSubmitting(false);
    }
  }

  const meta = generation?.metadata ?? null;
  const metricCounts = meta?.metric_counts
    ? Object.entries(meta.metric_counts)
    : [];

  return (
    <section className="panel" aria-labelledby="generate-heading">
      <div className="panel-header">
        <h2 id="generate-heading">Generate Suite</h2>
      </div>

      {error && (
        <div className="state-box state-error" role="alert">
          <span>{error}</span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => loadApps()}
          >
            Retry
          </button>
        </div>
      )}

      <form className="gen-form" onSubmit={handleSubmit}>
        <div className="gen-grid">
          <label className="control-label">
            <span>App</span>
            <select
              aria-label="App"
              value={appId}
              disabled={loadingApps}
              onChange={(e) => setAppId(e.target.value)}
            >
              {apps.length === 0 && (
                <option value="">
                  {loadingApps ? "Loading apps…" : "No apps found"}
                </option>
              )}
              {apps.map((app) => (
                <option key={app.id} value={app.id}>
                  {app.name}
                </option>
              ))}
            </select>
          </label>

          <label className="control-label">
            <span>Suite name (optional)</span>
            <input
              type="text"
              aria-label="Suite name"
              placeholder="generated (seed 7)"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>

          <label className="control-label">
            <span>Size (20 to 1000)</span>
            <input
              type="number"
              aria-label="Size"
              min={20}
              max={1000}
              value={size}
              onChange={(e) => setSize(Number(e.target.value))}
            />
          </label>

          <label className="control-label">
            <span>Random seed</span>
            <input
              type="number"
              aria-label="Random seed"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value))}
            />
          </label>
        </div>

        <div className="control-label">
          <span>Seed file (markdown or JSON, optional with discovery mode)</span>
          <input
            type="file"
            aria-label="Upload seed file"
            accept=".md,.txt,.json"
            onChange={handleFileUpload}
          />
          <textarea
            aria-label="Seed file text"
            rows={7}
            className="seed-textarea mono"
            placeholder="## Facts&#10;### en&#10;Q: What is your return policy?&#10;A: Returns accepted within 30 days.&#10;Key: 30 days"
            value={seedText}
            onChange={(e) => setSeedText(e.target.value)}
          />
        </div>

        <fieldset className="categories-fieldset">
          <legend>Categories</legend>
          <div className="categories-grid">
            {ALL_SUITE_CATEGORIES.map((cat) => (
              <label key={cat} className="checkbox-label">
                <input
                  type="checkbox"
                  checked={categories.includes(cat)}
                  onChange={() => toggleCategory(cat)}
                />
                <span>{cat}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <div className="gen-options">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={useTemplatesOnly}
              onChange={(e) => setUseTemplatesOnly(e.target.checked)}
            />
            <span>No LLM (templates only)</span>
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={allowExternalLlm}
              onChange={(e) => setAllowExternalLlm(e.target.checked)}
            />
            <span>Allow external LLM (discovery mode)</span>
          </label>
        </div>

        {allowExternalLlm && (
          <div
            className="warnings-box"
            role="note"
            data-testid="external-llm-warning"
          >
            <strong>Warning:</strong> Discovery mode sends the app&apos;s
            replies to a free-tier LLM provider. Never use real user data or
            production secrets.
          </div>
        )}

        <div>
          <button
            type="submit"
            className="btn-primary"
            disabled={submitting || isPolling || !appId}
          >
            {submitting || isPolling ? "Generating…" : "Generate suite"}
          </button>
        </div>
      </form>

      {(submitting || isPolling) && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="gen-working"
          style={{ marginTop: "1rem" }}
        >
          Working… this can take up to a minute ({elapsedSeconds}s elapsed)
        </div>
      )}

      {generation && (
        <div className="compare-report" data-testid="generation-result">
          <div className="summary-card">
            <div className="summary-top">
              <div>
                <strong className="mono">Suite {generation.suite_id}</strong>{" "}
                <span
                  className={`badge ${
                    generation.status === "failed"
                      ? "badge-failed"
                      : generation.status === "running"
                      ? "badge-running"
                      : "badge-completed"
                  }`}
                  data-testid="gen-status-badge"
                >
                  {generation.status ?? "unknown"}
                </span>
              </div>
              {meta?.path && (
                <span className="mono" data-testid="gen-path">
                  Path: {meta.path}
                </span>
              )}
            </div>

            {generation.error && (
              <p className="text-error" data-testid="gen-error">
                {generation.error}
              </p>
            )}

            {meta && (
              <div className="gen-meta">
                <p data-testid="gen-model">
                  <strong>Model:</strong>{" "}
                  {meta.model && meta.model.length > 0
                    ? meta.model.join(", ")
                    : "none (templates only)"}
                </p>
                <p data-testid="gen-suspect">
                  <strong>Cases:</strong> {meta.included ?? 0} included /{" "}
                  {meta.generated ?? 0} generated •{" "}
                  <strong>{meta.suspect ?? 0} excluded as suspect</strong>
                </p>

                {metricCounts.length > 0 && (
                  <div className="table-wrap" data-testid="gen-metric-counts">
                    <table>
                      <thead>
                        <tr>
                          <th>Metric</th>
                          <th>Cases</th>
                          <th>Groups</th>
                        </tr>
                      </thead>
                      <tbody>
                        {metricCounts.map(([metric, count]) => (
                          <tr key={metric}>
                            <td className="mono">{metric}</td>
                            <td className="mono">{count}</td>
                            <td className="mono">
                              {meta.group_counts?.[metric] ?? "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {meta.warnings && meta.warnings.length > 0 && (
                  <div className="warnings-box" data-testid="gen-warnings">
                    <strong>Warnings</strong>
                    <ul>
                      {meta.warnings.map((w, idx) => (
                        <li key={`${idx}-${w}`}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {meta.review && (
                  <div className="detail-block" data-testid="gen-review">
                    <strong>Review (suite-review.md)</strong>
                    <pre className="json-block">{meta.review}</pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
