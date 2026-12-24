import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  AppConnectionSettings,
  AppListItem,
  ConnectionTestResult,
  UpdateAppConnectionRequest,
  formatApiError,
} from "../api";
import { shortId } from "../utils/format";

interface AppsPageProps {
  client: ApiClient;
}

const VALID_KEY_VAR_RE = /^(QE_API_KEY|[A-Za-z0-9_]*_TEST_KEY)$/;

type PresetKey = "simple" | "openai" | "x-api-key";

const PRESETS: Record<
  PresetKey,
  {
    label: string;
    key_header: string;
    key_prefix: string;
    headers: string;
    body: string;
    reply_path: string;
  }
> = {
  simple: {
    label: "Simple (demo apps)",
    key_header: "Authorization",
    key_prefix: "Bearer",
    headers: "{}",
    body: "",
    reply_path: "reply",
  },
  openai: {
    label: "OpenAI-style",
    key_header: "Authorization",
    key_prefix: "Bearer",
    headers: "{}",
    body: JSON.stringify(
      {
        model: "MODEL",
        stream: false,
        messages: [{ role: "user", content: "{{question}}" }],
      },
      null,
      2
    ),
    reply_path: "choices.0.message.content",
  },
  "x-api-key": {
    label: "x-api-key (Anthropic-style)",
    key_header: "x-api-key",
    key_prefix: "",
    headers: JSON.stringify({ "anthropic-version": "2023-06-01" }, null, 2),
    body: JSON.stringify(
      {
        model: "MODEL",
        max_tokens: 500,
        messages: [{ role: "user", content: "{{question}}" }],
      },
      null,
      2
    ),
    reply_path: "content.0.text",
  },
};

export function AppsPage({ client }: AppsPageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Add app form
  const [newName, setNewName] = useState("");
  const [newEndpoint, setNewEndpoint] = useState("");
  const [newKeyVar, setNewKeyVar] = useState("");
  const [newDailyLimit, setNewDailyLimit] = useState("");
  const [creating, setCreating] = useState(false);
  const [createMessage, setCreateMessage] = useState<string | null>(null);

  // Connection settings
  const [settings, setSettings] = useState<AppConnectionSettings | null>(null);
  const [loadingSettings, setLoadingSettings] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [keyHeader, setKeyHeader] = useState("Authorization");
  const [keyPrefix, setKeyPrefix] = useState("Bearer");
  const [headersText, setHeadersText] = useState("{}");
  const [bodyText, setBodyText] = useState("");
  const [replyPath, setReplyPath] = useState("reply");
  const [maxParallel, setMaxParallel] = useState(4);
  const [rpm, setRpm] = useState("");
  const [timeoutS, setTimeoutS] = useState(30);
  const [dailyLimitText, setDailyLimitText] = useState("");
  // Write-only fields: stay empty unless the user wants to replace them.
  const [writeEndpoint, setWriteEndpoint] = useState("");
  const [writeHealthUrl, setWriteHealthUrl] = useState("");
  const [writeAuthEnvVar, setWriteAuthEnvVar] = useState("");

  // Connection test
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ConnectionTestResult | null>(
    null
  );

  const loadApps = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await client.listApps();
      setApps(list);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load apps"));
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    loadApps();
  }, [loadApps]);

  const hydrateForm = useCallback((conn: AppConnectionSettings) => {
    setSettings(conn);
    setKeyHeader(conn.key_header || "Authorization");
    setKeyPrefix(conn.key_prefix ?? "");
    setHeadersText(JSON.stringify(conn.headers ?? {}, null, 2));
    setBodyText(conn.body ? JSON.stringify(conn.body, null, 2) : "");
    setReplyPath(conn.response?.reply || "reply");
    setMaxParallel(conn.max_parallel || 4);
    setRpm(conn.requests_per_minute ? String(conn.requests_per_minute) : "");
    setTimeoutS(conn.timeout_s || 30);
    setDailyLimitText(
      conn.daily_limit !== null && conn.daily_limit !== undefined
        ? String(conn.daily_limit)
        : ""
    );
    setWriteEndpoint("");
    setWriteHealthUrl("");
    setWriteAuthEnvVar("");
  }, []);

  async function selectApp(appId: string) {
    setSelectedAppId(appId);
    setLoadingSettings(true);
    setSaveMessage(null);
    setTestResult(null);
    setError(null);
    try {
      const conn = await client.getAppConnection(appId);
      hydrateForm(conn);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load connection settings"));
      setSettings(null);
    } finally {
      setLoadingSettings(false);
    }
  }

  function applyPreset(presetKey: PresetKey) {
    const p = PRESETS[presetKey];
    setKeyHeader(p.key_header);
    setKeyPrefix(p.key_prefix);
    setHeadersText(p.headers);
    setBodyText(p.body);
    setReplyPath(p.reply_path);
    setSaveMessage(
      `Applied "${p.label}" preset. Click Save settings to store it.`
    );
  }

  async function handleCreateApp(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setCreateMessage(null);
    const trimmedName = newName.trim();
    const trimmedUrl = newEndpoint.trim();
    const trimmedKeyVar = newKeyVar.trim();

    if (!trimmedName || !trimmedUrl || !trimmedKeyVar) {
      setError("Enter a name, web address, and key variable name.");
      return;
    }
    if (!VALID_KEY_VAR_RE.test(trimmedKeyVar)) {
      setError(
        "The key variable name must end in _TEST_KEY (or be QE_API_KEY). Do not paste the key itself."
      );
      return;
    }
    if (writeAuthEnvVar && !VALID_KEY_VAR_RE.test(writeAuthEnvVar.trim())) {
      setError("The key variable name must end in _TEST_KEY.");
      return;
    }

    setCreating(true);
    try {
      const parsedLimit = newDailyLimit.trim()
        ? Number(newDailyLimit.trim())
        : undefined;
      const created = await client.createApp({
        name: trimmedName,
        endpoint_url: trimmedUrl,
        auth_env_var: trimmedKeyVar,
        daily_limit:
          parsedLimit !== undefined && !Number.isNaN(parsedLimit)
            ? parsedLimit
            : undefined,
      });
      setCreateMessage(
        `Added app "${trimmedName}" (${shortId(created.id)}). Put the key in the server's .env as ${trimmedKeyVar}.`
      );
      setNewName("");
      setNewEndpoint("");
      setNewKeyVar("");
      setNewDailyLimit("");
      const list = await client.listApps();
      setApps(list);
      await selectApp(created.id);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to create app"));
    } finally {
      setCreating(false);
    }
  }

  async function handleSaveSettings(e: FormEvent) {
    e.preventDefault();
    if (!selectedAppId) return;
    setError(null);
    setSaveMessage(null);

    let parsedHeaders: Record<string, string> = {};
    try {
      const h = headersText.trim() ? JSON.parse(headersText) : {};
      if (!h || typeof h !== "object" || Array.isArray(h)) {
        throw new Error("Headers must be a JSON object.");
      }
      parsedHeaders = h as Record<string, string>;
    } catch (err: unknown) {
      setError(
        err instanceof Error ? `Invalid headers JSON: ${err.message}` : "Invalid headers JSON"
      );
      return;
    }

    let parsedBody: Record<string, unknown> | null = null;
    if (bodyText.trim()) {
      try {
        const b = JSON.parse(bodyText);
        if (!b || typeof b !== "object" || Array.isArray(b)) {
          throw new Error("Body template must be a JSON object.");
        }
        parsedBody = b as Record<string, unknown>;
      } catch (err: unknown) {
        setError(
          err instanceof Error ? `Invalid body JSON: ${err.message}` : "Invalid body JSON"
        );
        return;
      }
    }

    if (writeAuthEnvVar.trim() && !VALID_KEY_VAR_RE.test(writeAuthEnvVar.trim())) {
      setError(
        "The key variable name must end in _TEST_KEY (or be QE_API_KEY). Do not paste the key itself."
      );
      return;
    }

    const payload: UpdateAppConnectionRequest = {
      key_header: keyHeader.trim() || "Authorization",
      key_prefix: keyPrefix,
      headers: parsedHeaders,
      body: parsedBody,
      response: { reply: replyPath.trim() || "reply", debug: "debug" },
      max_parallel: Number(maxParallel) || 4,
      requests_per_minute: rpm.trim() ? Number(rpm.trim()) : null,
      timeout_s: Number(timeoutS) || 30,
      daily_limit: dailyLimitText.trim() ? Number(dailyLimitText.trim()) : null,
    };
    if (writeEndpoint.trim()) payload.endpoint_url = writeEndpoint.trim();
    if (writeHealthUrl.trim()) payload.health_url = writeHealthUrl.trim();
    if (writeAuthEnvVar.trim()) payload.auth_env_var = writeAuthEnvVar.trim();

    setSaving(true);
    try {
      const updated = await client.updateAppConnection(selectedAppId, payload);
      hydrateForm(updated);
      setSaveMessage("Connection settings saved.");
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to save connection settings"));
    } finally {
      setSaving(false);
    }
  }

  async function handleTestConnection() {
    if (!selectedAppId) return;
    setTesting(true);
    setTestResult(null);
    setError(null);
    try {
      const result = await client.testAppConnection(
        selectedAppId,
        { message: "Hello", language: "en" },
        { timeoutS: Number(timeoutS) || settings?.timeout_s || 30 }
      );
      setTestResult(result);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to test connection"));
    } finally {
      setTesting(false);
    }
  }

  const selectedApp = apps.find((a) => a.id === selectedAppId) ?? null;

  return (
    <section className="panel" aria-labelledby="apps-heading">
      <div className="panel-header">
        <div>
          <h2 id="apps-heading">Apps & Connections</h2>
          <p className="legend-note">
            Never enter an API key here. Enter the <strong>name</strong> of the
            environment variable (ending in <code>_TEST_KEY</code>) and put the
            actual key in the server&apos;s <code>.env</code> file under that
            name.
          </p>
        </div>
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

      {createMessage && (
        <div className="state-box state-info" role="status">
          {createMessage}
        </div>
      )}

      <div className="compare-section">
        <h3>Add a chatbot</h3>
        <form className="gen-form" onSubmit={handleCreateApp}>
          <div className="gen-grid">
            <label className="control-label">
              <span>App name</span>
              <input
                type="text"
                aria-label="App name"
                placeholder="Acme Store"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Web address (endpoint URL)</span>
              <input
                type="text"
                aria-label="Endpoint URL"
                placeholder="http://127.0.0.1:8001/chat"
                value={newEndpoint}
                onChange={(e) => setNewEndpoint(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Key variable name (in server .env)</span>
              <input
                type="text"
                aria-label="Key variable name"
                placeholder="MOCK_APP_TEST_KEY"
                value={newKeyVar}
                onChange={(e) => setNewKeyVar(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Daily message limit (optional)</span>
              <input
                type="number"
                aria-label="Daily message limit"
                min={1}
                placeholder="Default (100, or none on localhost)"
                value={newDailyLimit}
                onChange={(e) => setNewDailyLimit(e.target.value)}
              />
            </label>
          </div>
          <div>
            <button
              type="submit"
              className="btn-primary"
              disabled={creating}
            >
              {creating ? "Adding…" : "Add app"}
            </button>
          </div>
        </form>
      </div>

      <div className="compare-section">
        <h3>Registered apps</h3>
        {loading ? (
          <div className="state-box">Loading apps…</div>
        ) : apps.length === 0 ? (
          <div className="state-box">No apps yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>ID</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {apps.map((app) => (
                  <tr
                    key={app.id}
                    className={selectedAppId === app.id ? "row-selected" : ""}
                    data-testid={`app-row-${app.id}`}
                  >
                    <td>{app.name}</td>
                    <td className="mono">{shortId(app.id)}</td>
                    <td>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => selectApp(app.id)}
                      >
                        Connection settings
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedApp && (
        <div
          className="compare-section"
          data-testid="connection-settings-section"
        >
          <h3>
            Connection settings: {selectedApp.name} ({shortId(selectedApp.id)})
          </h3>

          {loadingSettings ? (
            <div className="state-box">Loading connection settings…</div>
          ) : settings ? (
            <>
              <div className="meta-notes" data-testid="connection-status-meta">
                <p>
                  <strong>Key on server:</strong>{" "}
                  {settings.key_is_set ? (
                    <span className="badge badge-completed">set</span>
                  ) : (
                    <span className="badge badge-failed">missing</span>
                  )}{" "}
                  • <strong>Sent today:</strong> {settings.sent_today}
                  {settings.daily_limit !== null ? (
                    <>
                      {" "}
                      / {settings.daily_limit} ({settings.left_today ?? 0} left
                      today)
                    </>
                  ) : (
                    " (no daily limit)"
                  )}
                </p>
              </div>

              <div className="controls" data-testid="connection-presets">
                <span className="small-note muted">Presets:</span>
                {(Object.keys(PRESETS) as PresetKey[]).map((key) => (
                  <button
                    key={key}
                    type="button"
                    className="btn-secondary"
                    onClick={() => applyPreset(key)}
                  >
                    {PRESETS[key].label}
                  </button>
                ))}
              </div>

              {saveMessage && (
                <div className="state-box state-info" role="status">
                  {saveMessage}
                </div>
              )}

              <form className="gen-form" onSubmit={handleSaveSettings}>
                <div className="gen-grid">
                  <label className="control-label">
                    <span>Key header</span>
                    <input
                      type="text"
                      aria-label="Key header"
                      value={keyHeader}
                      onChange={(e) => setKeyHeader(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Key prefix (empty for key alone)</span>
                    <input
                      type="text"
                      aria-label="Key prefix"
                      value={keyPrefix}
                      onChange={(e) => setKeyPrefix(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Reply field path</span>
                    <input
                      type="text"
                      aria-label="Reply field path"
                      value={replyPath}
                      onChange={(e) => setReplyPath(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Timeout (seconds)</span>
                    <input
                      type="number"
                      aria-label="Timeout seconds"
                      min={1}
                      max={600}
                      value={timeoutS}
                      onChange={(e) => setTimeoutS(Number(e.target.value))}
                    />
                  </label>
                  <label className="control-label">
                    <span>Max parallel messages</span>
                    <input
                      type="number"
                      aria-label="Max parallel"
                      min={1}
                      max={20}
                      value={maxParallel}
                      onChange={(e) => setMaxParallel(Number(e.target.value))}
                    />
                  </label>
                  <label className="control-label">
                    <span>Requests per minute (blank = no limit)</span>
                    <input
                      type="number"
                      aria-label="Requests per minute"
                      min={1}
                      max={6000}
                      value={rpm}
                      onChange={(e) => setRpm(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Daily limit (blank = no limit)</span>
                    <input
                      type="number"
                      aria-label="Connection daily limit"
                      min={1}
                      value={dailyLimitText}
                      onChange={(e) => setDailyLimitText(e.target.value)}
                    />
                  </label>
                </div>

                <div className="gen-grid">
                  <label className="control-label">
                    <span>Replace endpoint URL (leave empty to keep)</span>
                    <input
                      type="text"
                      aria-label="Replace endpoint URL"
                      placeholder="Kept if left empty"
                      value={writeEndpoint}
                      onChange={(e) => setWriteEndpoint(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Replace health URL (leave empty to keep)</span>
                    <input
                      type="text"
                      aria-label="Replace health URL"
                      placeholder="Kept if left empty"
                      value={writeHealthUrl}
                      onChange={(e) => setWriteHealthUrl(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Replace key variable name (leave empty to keep)</span>
                    <input
                      type="text"
                      aria-label="Replace key variable name"
                      placeholder="Kept if left empty"
                      value={writeAuthEnvVar}
                      onChange={(e) => setWriteAuthEnvVar(e.target.value)}
                    />
                  </label>
                </div>

                <label className="control-label">
                  <span>Extra headers (JSON object, never secrets)</span>
                  <textarea
                    aria-label="Extra headers"
                    rows={3}
                    className="seed-textarea mono"
                    value={headersText}
                    onChange={(e) => setHeadersText(e.target.value)}
                  />
                </label>

                <label className="control-label">
                  <span>
                    JSON body template (optional; use <code>{"{{question}}"}</code>{" "}
                    and <code>{"{{language}}"}</code>)
                  </span>
                  <textarea
                    aria-label="JSON body template"
                    rows={5}
                    className="seed-textarea mono"
                    placeholder='Leave empty for simple {"message", "language"}'
                    value={bodyText}
                    onChange={(e) => setBodyText(e.target.value)}
                  />
                </label>

                <div className="controls">
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={saving}
                  >
                    {saving ? "Saving…" : "Save settings"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={testing}
                    onClick={handleTestConnection}
                  >
                    {testing ? "Testing…" : "Test connection"}
                  </button>
                </div>
              </form>

              {testResult && (
                <div
                  className={`state-box ${
                    testResult.ok ? "state-info" : "state-error"
                  }`}
                  role="status"
                  data-testid="connection-test-result"
                >
                  <div>
                    <strong>
                      {testResult.ok
                        ? "Connection OK"
                        : `Connection failed (${testResult.problem ?? "error"})`}
                    </strong>
                    {testResult.http_status !== null && (
                      <span className="mono">
                        {" "}
                        • HTTP {testResult.http_status}
                      </span>
                    )}
                    {testResult.latency_ms !== null && (
                      <span className="mono">
                        {" "}
                        • {testResult.latency_ms} ms
                      </span>
                    )}
                  </div>
                  <p>{testResult.message}</p>
                  {testResult.reply && (
                    <p className="mono small-note">
                      Reply preview: {testResult.reply}
                    </p>
                  )}
                  {testResult.problem === "reply_not_found" &&
                    testResult.fields.length > 0 && (
                      <div data-testid="reply-field-choices">
                        <p className="small-note">
                          Pick a reply field found in the response:
                        </p>
                        <div className="controls">
                          {testResult.fields.map((field) => (
                            <button
                              key={field}
                              type="button"
                              className="btn-secondary mono"
                              onClick={() => {
                                setReplyPath(field);
                                setSaveMessage(
                                  `Set reply field path to "${field}". Click Save settings to store it.`
                                );
                              }}
                            >
                              {field}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                </div>
              )}
            </>
          ) : null}
        </div>
      )}
    </section>
  );
}
