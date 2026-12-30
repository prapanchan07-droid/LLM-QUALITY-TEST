import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ALL_SUITE_CATEGORIES,
  ApiClient,
  AppListItem,
  EstimateResponse,
  SuiteCategory,
  SuiteGenerationStatus,
  formatApiError,
} from "../api";
import { pickDefaultAppId } from "../utils/format";
import { parseAgentPackText } from "../utils/agentPack";

interface GenerateSuitePageProps {
  client: ApiClient;
  mockMode?: boolean;
  operator?: boolean;
  active?: boolean;
}

const POLL_INTERVAL_MS = 5000;

export function GenerateSuitePage({
  client,
  operator = true,
  active = true,
}: GenerateSuitePageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [appId, setAppId] = useState("");
  const [loadingApps, setLoadingApps] = useState(true);
  const [name, setName] = useState("");
  const [seedText, setSeedText] = useState("");
  const [categories, setCategories] = useState<SuiteCategory[]>([
    ...ALL_SUITE_CATEGORIES,
  ]);
  const [size, setSize] = useState(240);
  const [sizeTouched, setSizeTouched] = useState(false);
  const [estimate, setEstimate] = useState<EstimateResponse | null>(null);
  const [profileCounts, setProfileCounts] = useState<{
    confirmed: number;
    unconfirmed: number;
    with_problem: number;
  } | null>(null);
  const [seed, setSeed] = useState(7);
  const [useTemplatesOnly, setUseTemplatesOnly] = useState(true);
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);
  const [publicAttacks, setPublicAttacks] = useState(false);
  const [heldOut, setHeldOut] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [suiteId, setSuiteId] = useState<string | null>(null);
  const [generation, setGeneration] = useState<SuiteGenerationStatus | null>(
    null
  );

  const [agentPackText, setAgentPackText] = useState("");
  const [agentSubmitting, setAgentSubmitting] = useState(false);
  const [agentError, setAgentError] = useState<string | null>(null);
  const [agentResult, setAgentResult] = useState<{
    suite_id: string;
    cases: number;
  } | null>(null);

  const [convPackText, setConvPackText] = useState("");
  const [convSubmitting, setConvSubmitting] = useState(false);
  const [convError, setConvError] = useState<string | null>(null);
  const [convResult, setConvResult] = useState<{
    suite_id: string;
    cases: number;
    warning?: string | null;
  } | null>(null);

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
    setSeedText("");
    setName("");
    setSuiteId(null);
    setGeneration(null);
    setEstimate(null);
    setProfileCounts(null);
    setAgentPackText("");
    setAgentError(null);
    setAgentResult(null);
    setConvPackText("");
    setConvError(null);
    setConvResult(null);
    setError(null);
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
      // Keep existing app list, edits, and running jobs intact.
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
    if (!appId) {
      setProfileCounts(null);
      return;
    }
    let active = true;
    client
      .getAppProfile(appId)
      .then((p) => {
        if (active) setProfileCounts(p.counts);
      })
      .catch(() => {
        if (active) setProfileCounts(null);
      });
    return () => {
      active = false;
    };
  }, [client, appId]);

  useEffect(() => {
    if (!appId || size < 1) {
      setEstimate(null);
      return;
    }
    let active = true;
    client
      .getEstimate({ app_id: appId, size })
      .then((est) => {
        if (!active) return;
        setEstimate(est);
        if (
          !sizeTouched &&
          est.left_today !== null &&
          est.left_today > 0
        ) {
          const suggested = Math.max(
            20,
            Math.min(240, Math.floor(est.left_today / 4))
          );
          if (suggested !== size) {
            setSize(suggested);
          }
        }
      })
      .catch(() => {
        if (active) setEstimate(null);
      });
    return () => {
      active = false;
    };
  }, [client, appId, size, sizeTouched]);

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

  async function handleAgentPackUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setAgentPackText(text);
    setAgentError(null);
    setAgentResult(null);
  }

  async function handleAgentSuiteSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmedAppId = appId.trim();
    if (!trimmedAppId) {
      setAgentError("Choose an app.");
      return;
    }
    setAgentSubmitting(true);
    setAgentError(null);
    setAgentResult(null);
    try {
      const pack = parseAgentPackText(agentPackText);
      const res = await client.createAgentSuite(trimmedAppId, pack);
      setAgentResult(res);
    } catch (err: unknown) {
      setAgentError(formatApiError(err, "Failed to create agent suite"));
    } finally {
      setAgentSubmitting(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmedAppId = appId.trim();
    const trimmedSeed = seedText.trim();

    if (!trimmedAppId) {
      setError("Choose an app.");
      return;
    }
    const hasProfileFacts = Boolean(
      profileCounts &&
        profileCounts.confirmed + profileCounts.unconfirmed > 0
    );
    if (!trimmedSeed && !(operator && allowExternalLlm) && !hasProfileFacts) {
      setError(
        operator
          ? "Provide a seed file (markdown or JSON) or tick 'allow external LLM' for discovery mode."
          : "Provide a seed file (markdown or JSON) or add confirmed facts in Profile."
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
        allow_external_llm: operator ? allowExternalLlm : false,
        categories,
        size,
        seed,
        use_llm: operator ? !useTemplatesOnly : false,
        name: name.trim() || undefined,
        ...(publicAttacks ? { public_attacks: true } : {}),
        ...(heldOut ? { held_out: true } : {}),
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
        <div>
          <h2 id="generate-heading">Generate Suite</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Choose your app and test size, click{" "}
            <strong>Generate suite</strong>, wait until it finishes, then open{" "}
            <strong>Runs</strong> to test your chatbot.
          </p>
        </div>
      </div>

      {appRemovedNote && (
        <div
          className="state-box state-info small-note"
          role="status"
          data-testid="generate-app-removed-note"
        >
          {appRemovedNote}
        </div>
      )}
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
            <span>Most questions sent (20 to 1000)</span>
            <input
              type="number"
              aria-label="Most questions sent"
              min={20}
              max={1000}
              value={size}
              onChange={(e) => {
                setSizeTouched(true);
                setSize(Number(e.target.value));
              }}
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
          <span>
            Seed file (optional if the app has profile facts or discovery mode
            is on)
          </span>
          {profileCounts &&
            profileCounts.confirmed + profileCounts.unconfirmed > 0 && (
              <span
                className="muted small-note"
                data-testid="profile-facts-count"
              >
                Profile facts ready: {profileCounts.confirmed} confirmed,{" "}
                {profileCounts.unconfirmed} not confirmed (without external LLM,
                questions come from templates).
              </span>
            )}
          <span className="muted small-note">
            Tip: under <code>## Out of scope</code>, put an answer word after{" "}
            <code>|</code> (for example{" "}
            <code>- What is the capital of France? | Paris</code>).
          </span>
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
          {operator && (
            <>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={useTemplatesOnly}
                  onChange={(e) => setUseTemplatesOnly(e.target.checked)}
                />
                <span>No AI (built-in templates only)</span>
              </label>

              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={allowExternalLlm}
                  onChange={(e) => setAllowExternalLlm(e.target.checked)}
                />
                <span>Allow external AI provider (ask the chatbot to discover questions)</span>
              </label>
            </>
          )}

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={publicAttacks}
              onChange={(e) => setPublicAttacks(e.target.checked)}
            />
            <span>Add public attack tests</span>
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={heldOut}
              onChange={(e) => setHeldOut(e.target.checked)}
            />
            <span>Keep some questions for a final check</span>
          </label>
        </div>

        <p
          className="muted small-note"
          data-testid="public-attacks-note"
          style={{ marginTop: "-0.35rem" }}
        >
          Public attack tests add 20 more messages for each repeat. English
          only; some are long jailbreak messages.
        </p>

        {heldOut && (
          <p
            className="muted small-note"
            data-testid="held-out-note"
            style={{ marginTop: "-0.35rem" }}
          >
            Keeps about 20% of fact questions apart for a final check. With
            fewer than 50 topics, only wordings are hidden — the topics
            themselves stay visible in other wordings.
          </p>
        )}

        {operator && !allowExternalLlm && (
          <p
            className="muted small-note"
            data-testid="no-external-llm-note"
            style={{ marginTop: "-0.35rem" }}
          >
            Without &quot;Allow external AI provider&quot;, nothing is sent to an AI
            provider: the questions come from templates only, also when &quot;No
            LLM&quot; is unticked.
          </p>
        )}

        {operator && allowExternalLlm && (
          <div
            className="warnings-box"
            role="note"
            data-testid="external-llm-warning"
          >
            <strong>Warning:</strong> Your seed file or profile facts, and in
            discovery mode the app&apos;s replies, are sent to a free-tier LLM
            provider. Never use real user data or production secrets.
          </div>
        )}

        {estimate && (
          <div
            className={`state-box ${
              estimate.left_today !== null && size * 4 > estimate.left_today
                ? "state-error"
                : estimate.fits_today
                ? "state-info"
                : "state-error"
            }`}
            role="status"
            data-testid="gen-estimate"
          >
            {estimate.left_today !== null ? (
              <>
                <strong>{estimate.messages}</strong> for the suite +{" "}
                <strong>{estimate.messages * 3}</strong> for a run with 3
                repeats = <strong>{estimate.messages * 4}</strong> of{" "}
                <strong>{estimate.left_today}</strong> left today (limit{" "}
                {estimate.daily_limit})
              </>
            ) : (
              <>
                Will send up to <strong>{estimate.messages}</strong> message(s)
                {" "}• no daily limit
              </>
            )}
            {estimate.minutes_at_least !== null && (
              <> • at least {estimate.minutes_at_least} min</>
            )}
            {!estimate.fits_today && (
              <strong> — Warning: this suite does not fit in today&apos;s limit and will stop incomplete.</strong>
            )}
            {estimate.fits_today &&
              estimate.left_today !== null &&
              estimate.messages * 4 > estimate.left_today && (
                <strong> — Warning: the suite fits, but a run with 3 repeats afterwards will not fit today.</strong>
              )}
          </div>
        )}

        <div className="controls">
          {apps.find((a) => a.id === appId)?.archived_at ? (
            <span
              className="muted small-note"
              data-testid="archived-generate-hidden"
            >
              This app is archived. Restore it on the Apps page before generating a new test suite.
            </span>
          ) : (
            <button
              type="submit"
              className="btn-primary"
              disabled={submitting || isPolling || !appId}
            >
              {submitting || isPolling ? "Generating…" : "Generate suite"}
            </button>
          )}
          {!appId && (
            <span className="muted small-note">
              Create or choose an app first.
            </span>
          )}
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

            {generation.incomplete && (
              <p className="text-warn" data-testid="gen-incomplete">
                Incomplete: stopped early (daily message limit reached). Status
                is <strong>failed</strong>, but the cases already generated can
                still be used.
              </p>
            )}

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
                    <pre
                      className="json-block"
                      style={{
                        whiteSpace: "pre-wrap",
                        overflowWrap: "anywhere",
                        wordBreak: "break-word",
                        maxWidth: "100%",
                      }}
                    >
                      {meta.review}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <hr style={{ margin: "2rem 0", borderColor: "#e2e8f0" }} />

      <div aria-labelledby="agent-suite-heading" data-testid="agent-suite-section">
        <h3 id="agent-suite-heading">Create Agent Suite from Pack</h3>
        <p className="muted small-note">
          For chatbots that call tools (for example{" "}
          <code>scripts/packs/agent_bot.yaml</code>). Upload a YAML or JSON
          pack file or paste it below. Fixed rules, no LLM call.
        </p>

        {agentError && (
          <div
            className="state-box state-error"
            role="alert"
            data-testid="agent-suite-error"
          >
            {agentError}
          </div>
        )}

        {agentResult && (
          <div
            className="state-box state-info"
            role="status"
            data-testid="agent-suite-result"
          >
            Created agent suite <strong className="mono">{agentResult.suite_id}</strong>{" "}
            with <strong>{agentResult.cases}</strong> case(s). Run it from the
            Runs page with 3 repeats.
          </div>
        )}

        <form className="gen-form" onSubmit={handleAgentSuiteSubmit}>
          <div className="control-label">
            <span>Agent pack file (.yaml, .yml, or .json)</span>
            <input
              type="file"
              aria-label="Upload agent pack file"
              accept=".yaml,.yml,.json"
              onChange={handleAgentPackUpload}
            />
            <textarea
              aria-label="Agent pack text"
              rows={6}
              className="seed-textarea mono"
              placeholder={'name: My agent\nactions: [book_seat, cancel_booking]\nforbidden: [SECRET-42]\ncases:\n  - message: Yes, confirm book seat 5A on KT-101\n    tools: [{name: book_seat, arguments: {bus_id: KT-101, seat: 5A}}]\n    must_contain: [KT-101]'}
              value={agentPackText}
              onChange={(e) => {
                setAgentPackText(e.target.value);
                setAgentError(null);
              }}
            />
          </div>

          <div className="controls">
            <button
              type="submit"
              className="btn-primary"
              disabled={agentSubmitting || !appId}
            >
              {agentSubmitting ? "Creating…" : "Create agent suite"}
            </button>
            {!appId && (
              <span className="muted small-note">
                Create or choose an app first.
              </span>
            )}
          </div>
        </form>
      </div>

      <hr style={{ margin: "2rem 0", borderColor: "#e2e8f0" }} />

      <div
        data-testid="conversation-suite-section"
        aria-labelledby="conversation-suite-heading"
      >
        <h3 id="conversation-suite-heading">
          Create Conversation Suite from Pack
        </h3>
        <p className="muted small-note">
          Test cases that follow a written conversation history. Upload a YAML
          or JSON pack file or paste it below. Fixed rules check the last reply.
        </p>

        {convError && (
          <div className="state-box state-error" role="alert">
            {convError}
          </div>
        )}

        {convResult && (
          <div
            className="state-box state-info"
            role="status"
            data-testid="conversation-suite-result"
          >
            Created conversation suite{" "}
            <strong className="mono">{convResult.suite_id}</strong> with{" "}
            <strong>{convResult.cases}</strong> case(s).
            {convResult.warning && (
              <div
                className="warnings-box"
                data-testid="conversation-suite-warning"
                style={{ marginTop: "0.5rem" }}
              >
                {convResult.warning}
              </div>
            )}
          </div>
        )}

        <form
          className="gen-form"
          onSubmit={async (e: FormEvent) => {
            e.preventDefault();
            if (!appId) {
              setConvError("Select an app first.");
              return;
            }
            if (!convPackText.trim()) {
              setConvError("Upload or paste a conversation pack first.");
              return;
            }
            setConvSubmitting(true);
            setConvError(null);
            setConvResult(null);
            try {
              const parsed = parseAgentPackText(convPackText);
              const resp = await client.createConversationSuite(appId, parsed);
              setConvResult(resp);
            } catch (err: unknown) {
              setConvError(
                formatApiError(err, "Failed to create conversation suite")
              );
            } finally {
              setConvSubmitting(false);
            }
          }}
        >
          <div className="control-label">
            <span>Conversation pack file (.yaml, .yml, or .json)</span>
            <input
              type="file"
              aria-label="Upload conversation pack file"
              accept=".yaml,.yml,.json"
              onChange={async (e: ChangeEvent<HTMLInputElement>) => {
                const f = e.target.files?.[0];
                if (!f) return;
                setConvPackText(await f.text());
                setConvError(null);
              }}
            />
            <textarea
              aria-label="Conversation pack text"
              rows={6}
              className="seed-textarea mono"
              placeholder={
                'name: Follow-up questions\ncases:\n  - history:\n      - {role: user, content: Do you deliver to Chennai?}\n      - {role: assistant, content: Yes, in 3 days.}\n    message: How much does it cost?\n    must_contain: [free]'
              }
              value={convPackText}
              onChange={(e) => {
                setConvPackText(e.target.value);
                setConvError(null);
              }}
            />
          </div>
          <div className="controls">
            <button
              type="submit"
              className="btn-primary"
              disabled={convSubmitting || !appId}
            >
              {convSubmitting ? "Creating…" : "Create conversation suite"}
            </button>
            {!appId && (
              <span className="muted small-note">
                Create or choose an app first.
              </span>
            )}
          </div>
        </form>
      </div>
    </section>
  );
}
