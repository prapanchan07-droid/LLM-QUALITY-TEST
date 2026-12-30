import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiClient,
  AppConnectionSettings,
  AppListItem,
  ConnectionTestResult,
  UpdateAppConnectionRequest,
  formatApiError,
} from "../api";
import { formatLocalTime, shortId } from "../utils/format";

interface AppsPageProps {
  client: ApiClient;
  operator?: boolean;
}

const VALID_KEY_VAR_RE = /^(QE_API_KEY|[A-Za-z0-9_]*_TEST_KEY)$/;
const NON_OPERATOR_MAX_DAILY_LIMIT = 2000;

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

function hasModelPlaceholder(body: Record<string, unknown> | null): boolean {
  if (!body) return false;
  return (
    typeof body.model === "string" && body.model.trim().toUpperCase() === "MODEL"
  );
}

export function AppsPage({ client, operator = true }: AppsPageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [showArchived, setShowArchived] = useState(false);
  const [confirmArchiveId, setConfirmArchiveId] = useState<string | null>(null);
  const [archiveBusyId, setArchiveBusyId] = useState<string | null>(null);
  const [archiveMessage, setArchiveMessage] = useState<string | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  // Add app form
  const [newName, setNewName] = useState("");
  const [newEndpoint, setNewEndpoint] = useState("");
  const [newKeyVar, setNewKeyVar] = useState("");
  const [newDailyLimit, setNewDailyLimit] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createMessage, setCreateMessage] = useState<string | null>(null);

  // Connection settings
  const [settings, setSettings] = useState<AppConnectionSettings | null>(null);
  const [loadingSettings, setLoadingSettings] = useState(false);
  const [working, setWorking] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);

  const [keyHeader, setKeyHeader] = useState("Authorization");
  const [keyPrefix, setKeyPrefix] = useState("Bearer");
  const [headersText, setHeadersText] = useState("{}");
  const [bodyText, setBodyText] = useState("");
  const [replyPath, setReplyPath] = useState("reply");
  const [sourcesPath, setSourcesPath] = useState("");
  const [toolCallsPath, setToolCallsPath] = useState("");
  const [streamPath, setStreamPath] = useState("");
  const [streamEnd, setStreamEnd] = useState<"marker" | "close">("marker");
  const [maxParallel, setMaxParallel] = useState(4);
  const [rpm, setRpm] = useState("");
  const [timeoutS, setTimeoutS] = useState(30);
  const [dailyLimitText, setDailyLimitText] = useState("");
  // Write-only fields: stay empty unless the user wants to replace them.
  const [writeEndpoint, setWriteEndpoint] = useState("");
  const [writeHealthUrl, setWriteHealthUrl] = useState("");
  const [writeAuthEnvVar, setWriteAuthEnvVar] = useState("");

  // Connection test
  const [testResult, setTestResult] = useState<ConnectionTestResult | null>(
    null
  );

  // Chatbot key (write-only, never stored in browser)
  const [chatbotKey, setChatbotKey] = useState("");
  const [keyWorking, setKeyWorking] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);
  const [keyMessage, setKeyMessage] = useState<string | null>(null);

  const settingsRef = useRef<HTMLDivElement | null>(null);
  const testResultRef = useRef<HTMLDivElement | null>(null);

  const scrollToSettings = useCallback(() => {
    window.setTimeout(() => {
      settingsRef.current?.scrollIntoView?.({
        behavior: "smooth",
        block: "start",
      });
    }, 0);
  }, []);

  const scrollToTestResult = useCallback(() => {
    window.setTimeout(() => {
      testResultRef.current?.scrollIntoView?.({
        behavior: "smooth",
        block: "nearest",
      });
    }, 0);
  }, []);

  const loadApps = useCallback(async () => {
    setLoading(true);
    setListError(null);
    try {
      const list = await client.listApps(200, showArchived);
      setApps(list);
    } catch (err: unknown) {
      setListError(formatApiError(err, "Failed to load apps"));
    } finally {
      setLoading(false);
    }
  }, [client, showArchived]);

  async function handleConfirmArchive(app: AppListItem) {
    setArchiveBusyId(app.id);
    setArchiveError(null);
    setArchiveMessage(null);
    try {
      await client.archiveApp(app.id);
      setConfirmArchiveId(null);
      if (selectedAppId === app.id && !showArchived) {
        setSelectedAppId(null);
      }
      setArchiveMessage(
        `Archived "${app.name}". Its runs, comparisons, and gate results are kept.`
      );
      await loadApps();
    } catch (err: unknown) {
      const msg = formatApiError(err, "Failed to archive app");
      setArchiveError(
        /017|migration/i.test(msg)
          ? msg
          : `${msg} (If the database is older, migration 017_archive_apps.sql must be applied first.)`
      );
    } finally {
      setArchiveBusyId(null);
    }
  }

  async function handleRestoreApp(app: AppListItem) {
    setArchiveBusyId(app.id);
    setArchiveError(null);
    setArchiveMessage(null);
    try {
      await client.restoreApp(app.id);
      setArchiveMessage(`Restored "${app.name}". It can start new runs again.`);
      await loadApps();
    } catch (err: unknown) {
      setArchiveError(formatApiError(err, "Failed to restore app"));
    } finally {
      setArchiveBusyId(null);
    }
  }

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
    setSourcesPath(conn.response?.sources || "");
    setToolCallsPath(conn.response?.tool_calls || "");
    setStreamPath(conn.stream_path || "");
    setStreamEnd(conn.stream_end === "close" ? "close" : "marker");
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
    setDirty(false);
  }, []);

  async function selectApp(appId: string) {
    setSelectedAppId(appId);
    setLoadingSettings(true);
    setSaveMessage(null);
    setSettingsError(null);
    setTestResult(null);
    setChatbotKey("");
    setKeyError(null);
    setKeyMessage(null);
    scrollToSettings();
    try {
      const conn = await client.getAppConnection(appId);
      hydrateForm(conn);
      scrollToSettings();
    } catch (err: unknown) {
      setSettingsError(formatApiError(err, "Failed to load connection settings"));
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
    setDirty(true);
    setSettingsError(null);
    setSaveMessage(
      `Applied "${p.label}" preset (unsaved).${
        presetKey !== "simple"
          ? ' Replace "MODEL" with your model name, then click Save and test.'
          : " Click Save and test to apply."
      }`
    );
  }

  async function handleCreateApp(e: FormEvent) {
    e.preventDefault();
    setCreateError(null);
    setCreateMessage(null);
    const trimmedName = newName.trim();
    const trimmedUrl = newEndpoint.trim();
    const trimmedKeyVar = operator ? newKeyVar.trim() : "";

    if (!trimmedName || !trimmedUrl) {
      setCreateError("Enter a name and web address.");
      return;
    }
    if (trimmedKeyVar && !VALID_KEY_VAR_RE.test(trimmedKeyVar)) {
      setCreateError(
        "The key variable name must end in _TEST_KEY (or be QE_API_KEY). Do not paste the key itself."
      );
      return;
    }

    const parsedLimit = newDailyLimit.trim()
      ? Number(newDailyLimit.trim())
      : undefined;
    if (
      !operator &&
      parsedLimit !== undefined &&
      !Number.isNaN(parsedLimit) &&
      parsedLimit > NON_OPERATOR_MAX_DAILY_LIMIT
    ) {
      setCreateError(
        `Daily message limit cannot exceed ${NON_OPERATOR_MAX_DAILY_LIMIT}.`
      );
      return;
    }

    setCreating(true);
    try {
      const created = await client.createApp({
        name: trimmedName,
        endpoint_url: trimmedUrl,
        ...(trimmedKeyVar ? { auth_env_var: trimmedKeyVar } : {}),
        daily_limit:
          parsedLimit !== undefined && !Number.isNaN(parsedLimit)
            ? parsedLimit
            : undefined,
      });
      setCreateMessage(
        trimmedKeyVar
          ? `Added app "${trimmedName}" (${shortId(created.id)}). Put the key in the server's .env as ${trimmedKeyVar}.`
          : `Added app "${trimmedName}" (${shortId(created.id)}). Enter the chatbot key below to connect.`
      );
      setNewName("");
      setNewEndpoint("");
      setNewKeyVar("");
      setNewDailyLimit("");
      const list = await client.listApps(200, showArchived);
      setApps(list);
      await selectApp(created.id);
    } catch (err: unknown) {
      setCreateError(formatApiError(err, "Failed to create app"));
    } finally {
      setCreating(false);
    }
  }

  function buildChangedPayload(
    current: AppConnectionSettings
  ): { payload: UpdateAppConnectionRequest; error: string | null } {
    let parsedHeaders: Record<string, string> = {};
    try {
      const h = headersText.trim() ? JSON.parse(headersText) : {};
      if (!h || typeof h !== "object" || Array.isArray(h)) {
        throw new Error("Headers must be a JSON object.");
      }
      parsedHeaders = h as Record<string, string>;
    } catch (err: unknown) {
      return {
        payload: {},
        error:
          err instanceof Error
            ? `Invalid headers JSON: ${err.message}`
            : "Invalid headers JSON",
      };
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
        return {
          payload: {},
          error:
            err instanceof Error
              ? `Invalid body JSON: ${err.message}`
              : "Invalid body JSON",
        };
      }
    }

    if (hasModelPlaceholder(parsedBody)) {
      return {
        payload: {},
        error:
          'Replace the placeholder "MODEL" in the JSON body template with your actual model name before saving.',
      };
    }

    if (
      writeAuthEnvVar.trim() &&
      !VALID_KEY_VAR_RE.test(writeAuthEnvVar.trim())
    ) {
      return {
        payload: {},
        error:
          "The key variable name must end in _TEST_KEY (or be QE_API_KEY). Do not paste the key itself.",
      };
    }

    const payload: UpdateAppConnectionRequest = {};
    const nextKeyHeader = keyHeader.trim() || "Authorization";
    if (nextKeyHeader !== (current.key_header || "Authorization")) {
      payload.key_header = nextKeyHeader;
    }
    if (keyPrefix !== (current.key_prefix ?? "")) {
      payload.key_prefix = keyPrefix;
    }
    if (JSON.stringify(parsedHeaders) !== JSON.stringify(current.headers ?? {})) {
      payload.headers = parsedHeaders;
    }
    if (JSON.stringify(parsedBody) !== JSON.stringify(current.body ?? null)) {
      payload.body = parsedBody;
    }
    const nextReplyPath = replyPath.trim() || "reply";
    const nextSourcesPath = sourcesPath.trim();
    const nextToolCallsPath = toolCallsPath.trim();
    if (
      nextReplyPath !== (current.response?.reply || "reply") ||
      nextSourcesPath !== (current.response?.sources || "") ||
      nextToolCallsPath !== (current.response?.tool_calls || "")
    ) {
      const nextResponse: {
        reply?: string;
        debug?: string;
        sources?: string;
        tool_calls?: string;
      } = {
        reply: nextReplyPath,
        debug: current.response?.debug ?? "debug",
      };
      if (nextSourcesPath) {
        nextResponse.sources = nextSourcesPath;
      }
      if (nextToolCallsPath) {
        nextResponse.tool_calls = nextToolCallsPath;
      }
      payload.response = nextResponse;
    }
    const nextStreamPath = streamPath.trim() || null;
    if (nextStreamPath !== (current.stream_path ?? null)) {
      payload.stream_path = nextStreamPath;
    }
    if (streamEnd !== (current.stream_end === "close" ? "close" : "marker")) {
      payload.stream_end = streamEnd;
    }
    const nextParallel = Number(maxParallel) || 4;
    if (nextParallel !== (current.max_parallel || 4)) {
      payload.max_parallel = nextParallel;
    }
    const nextRpm = rpm.trim() ? Number(rpm.trim()) : null;
    if (nextRpm !== (current.requests_per_minute ?? null)) {
      payload.requests_per_minute = nextRpm;
    }
    const nextTimeout = Number(timeoutS) || 30;
    if (nextTimeout !== (current.timeout_s || 30)) {
      payload.timeout_s = nextTimeout;
    }
    const nextDailyLimit = dailyLimitText.trim()
      ? Number(dailyLimitText.trim())
      : null;
    if (
      !operator &&
      nextDailyLimit !== null &&
      !Number.isNaN(nextDailyLimit) &&
      nextDailyLimit > NON_OPERATOR_MAX_DAILY_LIMIT
    ) {
      return {
        payload: {},
        error: `Daily message limit cannot exceed ${NON_OPERATOR_MAX_DAILY_LIMIT}.`,
      };
    }
    if (nextDailyLimit !== (current.daily_limit ?? null)) {
      payload.daily_limit = nextDailyLimit;
    }
    if (writeEndpoint.trim()) payload.endpoint_url = writeEndpoint.trim();
    if (writeHealthUrl.trim()) payload.health_url = writeHealthUrl.trim();
    if (operator && writeAuthEnvVar.trim()) {
      payload.auth_env_var = writeAuthEnvVar.trim();
    }

    return { payload, error: null };
  }

  async function handleSaveAndTest(e: FormEvent) {
    e.preventDefault();
    if (!selectedAppId || !settings) return;
    setSettingsError(null);
    setSaveMessage(null);
    setTestResult(null);

    const { payload, error: validationError } = buildChangedPayload(settings);
    if (validationError) {
      setSettingsError(validationError);
      return;
    }

    setWorking(true);
    try {
      let activeSettings = settings;
      if (Object.keys(payload).length > 0) {
        activeSettings = await client.updateAppConnection(
          selectedAppId,
          payload
        );
        hydrateForm(activeSettings);
        setSaveMessage("Settings saved.");
      }

      const result = await client.testAppConnection(
        selectedAppId,
        { message: "Hello", language: "en" },
        { timeoutS: activeSettings.timeout_s || 30 }
      );
      setTestResult(result);
      scrollToTestResult();

      // Refresh sent_today / left_today after the test message was counted.
      try {
        const refreshed = await client.getAppConnection(selectedAppId);
        setSettings(refreshed);
      } catch {
        // Keep current settings if refresh fails.
      }
    } catch (err: unknown) {
      setSettingsError(formatApiError(err, "Failed to save and test connection"));
    } finally {
      setWorking(false);
    }
  }

  async function handleSaveChatbotKey() {
    if (!selectedAppId) return;
    const keyToSend = chatbotKey;
    if (!keyToSend.trim()) {
      setKeyError("Enter a chatbot key first.");
      return;
    }
    setKeyWorking(true);
    setKeyError(null);
    setKeyMessage(null);
    try {
      const updated = await client.setAppKey(selectedAppId, keyToSend);
      setChatbotKey("");
      setSettings(updated);
      setKeyMessage("Chatbot key saved (stored encrypted on the server).");
    } catch (err: unknown) {
      setChatbotKey("");
      setKeyError(formatApiError(err, "Failed to save chatbot key"));
    } finally {
      setKeyWorking(false);
    }
  }

  async function handleRemoveChatbotKey() {
    if (!selectedAppId) return;
    setKeyWorking(true);
    setKeyError(null);
    setKeyMessage(null);
    try {
      const updated = await client.deleteAppKey(selectedAppId);
      setChatbotKey("");
      setSettings(updated);
      setKeyMessage("Chatbot key removed.");
    } catch (err: unknown) {
      setKeyError(formatApiError(err, "Failed to remove chatbot key"));
    } finally {
      setKeyWorking(false);
    }
  }

  const selectedApp = apps.find((a) => a.id === selectedAppId) ?? null;

  return (
    <section className="panel" aria-labelledby="apps-heading">
      <div className="panel-header">
        <div>
          <h2 id="apps-heading">Apps & Connections</h2>
          <p className="legend-note">
            {operator ? (
              <>
                Use the <strong>Chatbot key</strong> field in Connection
                settings to store a key encrypted on the server, or name an
                environment variable (ending in <code>_TEST_KEY</code>) in the
                server&apos;s <code>.env</code> file.
              </>
            ) : (
              <>
                Add your chatbot using a public <code>https://</code> address,
                then enter its API key in the <strong>Chatbot key</strong>{" "}
                field in Connection settings. Keys are stored encrypted on the
                server and never shown again.
              </>
            )}
          </p>
        </div>
      </div>

      {listError && (
        <div className="state-box state-error" role="alert">
          <span>{listError}</span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => loadApps()}
          >
            Retry
          </button>
        </div>
      )}

      <div className="compare-section">
        <h3>Add a chatbot</h3>
        <form className="gen-form" onSubmit={handleCreateApp} noValidate>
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
            {operator && (
              <label className="control-label">
                <span>Key variable name (optional, in server .env)</span>
                <input
                  type="text"
                  aria-label="Key variable name"
                  placeholder="MOCK_APP_TEST_KEY"
                  value={newKeyVar}
                  onChange={(e) => setNewKeyVar(e.target.value)}
                />
              </label>
            )}
            <label className="control-label">
              <span>
                {operator
                  ? "Daily message limit (optional)"
                  : `Daily message limit (optional, max ${NON_OPERATOR_MAX_DAILY_LIMIT})`}
              </span>
              <input
                type="number"
                aria-label="Daily message limit"
                min={1}
                max={operator ? undefined : NON_OPERATOR_MAX_DAILY_LIMIT}
                placeholder={
                  operator
                    ? "Default (100 a day, none on localhost)"
                    : `Max ${NON_OPERATOR_MAX_DAILY_LIMIT} a day`
                }
                value={newDailyLimit}
                onChange={(e) => setNewDailyLimit(e.target.value)}
              />
            </label>
          </div>
          <div className="controls">
            <button type="submit" className="btn-primary" disabled={creating}>
              {creating ? "Adding…" : "Add app"}
            </button>
          </div>
          {createError && (
            <div className="state-box state-error" role="alert">
              {createError}
            </div>
          )}
          {createMessage && (
            <div className="state-box state-info" role="status">
              {createMessage}
            </div>
          )}
        </form>
      </div>

      <div className="compare-section">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "0.5rem",
          }}
        >
          <h3 style={{ margin: 0 }}>Registered apps</h3>
          <label className="checkbox-label">
            <input
              type="checkbox"
              data-testid="show-archived-toggle"
              checked={showArchived}
              onChange={(e) => {
                setShowArchived(e.target.checked);
                setConfirmArchiveId(null);
              }}
            />
            <span>Show archived</span>
          </label>
        </div>
        {archiveError && (
          <div
            className="state-box state-error"
            role="alert"
            data-testid="archive-error"
            style={{ marginTop: "0.5rem" }}
          >
            {archiveError}
          </div>
        )}
        {archiveMessage && (
          <div
            className="state-box state-info"
            role="status"
            data-testid="archive-message"
            style={{ marginTop: "0.5rem" }}
          >
            {archiveMessage}
          </div>
        )}
        {loading ? (
          <div className="state-box">Loading apps…</div>
        ) : apps.length === 0 ? (
          <div className="state-box">No apps yet.</div>
        ) : (
          <div className="table-wrap" style={{ marginTop: "0.5rem" }}>
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>ID</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {apps.map((app) => {
                  const isArchived = Boolean(app.archived_at);
                  const isConfirming = confirmArchiveId === app.id;
                  const isBusy = archiveBusyId === app.id;
                  return (
                    <tr
                      key={app.id}
                      className={selectedAppId === app.id ? "row-selected" : ""}
                      data-testid={`app-row-${app.id}`}
                    >
                      <td>
                        {app.name}{" "}
                        {isArchived && (
                          <span
                            className="badge badge-failed"
                            data-testid={`archived-badge-${app.id}`}
                            title={formatLocalTime(app.archived_at)}
                          >
                            archived
                          </span>
                        )}
                      </td>
                      <td className="mono">{shortId(app.id)}</td>
                      <td>
                        <div
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            gap: "0.5rem",
                            alignItems: "center",
                          }}
                        >
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => selectApp(app.id)}
                          >
                            Connection settings
                          </button>
                          {isArchived ? (
                            <button
                              type="button"
                              className="btn-secondary"
                              data-testid={`restore-app-${app.id}`}
                              disabled={isBusy}
                              onClick={() => handleRestoreApp(app)}
                            >
                              {isBusy ? "Restoring…" : "Restore"}
                            </button>
                          ) : isConfirming ? (
                            <>
                              <span className="small-note muted">
                                Archive &ldquo;{app.name}&rdquo;? Runs stay
                                readable.
                              </span>
                              <button
                                type="button"
                                className="btn-primary"
                                data-testid={`confirm-archive-${app.id}`}
                                disabled={isBusy}
                                onClick={() => handleConfirmArchive(app)}
                              >
                                {isBusy ? "Archiving…" : "Confirm archive"}
                              </button>
                              <button
                                type="button"
                                className="btn-secondary"
                                disabled={isBusy}
                                onClick={() => setConfirmArchiveId(null)}
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="btn-secondary"
                              data-testid={`archive-app-${app.id}`}
                              disabled={isBusy}
                              onClick={() => {
                                setArchiveError(null);
                                setArchiveMessage(null);
                                setConfirmArchiveId(app.id);
                              }}
                            >
                              Archive
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedApp && (
        <div
          ref={settingsRef}
          className="compare-section"
          data-testid="connection-settings-section"
        >
          <h3>
            Connection settings: {selectedApp.name} ({shortId(selectedApp.id)}){" "}
            {dirty && (
              <span
                className="badge badge-incomplete"
                data-testid="unsaved-changes-badge"
              >
                unsaved changes
              </span>
            )}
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
                  )}
                  {settings.key_saved_at && (
                    <>
                      {" "}
                      <span
                        className="small-note muted"
                        data-testid="key-saved-at"
                      >
                        (saved {formatLocalTime(settings.key_saved_at)})
                      </span>
                    </>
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

              <div
                className="summary-card"
                style={{ marginBottom: "0.75rem" }}
                data-testid="chatbot-key-section"
              >
                <div className="controls">
                  <label className="control-label" style={{ flex: 1 }}>
                    <span>Chatbot key (stored encrypted on server)</span>
                    <input
                      type="password"
                      aria-label="Chatbot key"
                      placeholder="Enter new key (8–500 characters)"
                      autoComplete="new-password"
                      value={chatbotKey}
                      onChange={(e) => setChatbotKey(e.target.value)}
                    />
                  </label>
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={keyWorking || !chatbotKey.trim()}
                    onClick={handleSaveChatbotKey}
                  >
                    {keyWorking ? "Saving…" : "Save key"}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={keyWorking || !settings.key_is_set}
                    onClick={handleRemoveChatbotKey}
                  >
                    Remove key
                  </button>
                </div>
                {keyError && (
                  <div
                    className="state-box state-error"
                    role="alert"
                    style={{ marginTop: "0.5rem" }}
                  >
                    {keyError}
                  </div>
                )}
                {keyMessage && (
                  <div
                    className="state-box state-info"
                    role="status"
                    style={{ marginTop: "0.5rem" }}
                  >
                    {keyMessage}
                  </div>
                )}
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

              <form className="gen-form" onSubmit={handleSaveAndTest}>
                <div className="gen-grid">
                  <label className="control-label">
                    <span>Key header</span>
                    <input
                      type="text"
                      aria-label="Key header"
                      value={keyHeader}
                      onChange={(e) => {
                        setKeyHeader(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Key prefix (empty for key alone)</span>
                    <input
                      type="text"
                      aria-label="Key prefix"
                      value={keyPrefix}
                      onChange={(e) => {
                        setKeyPrefix(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Reply field path</span>
                    <input
                      type="text"
                      aria-label="Reply field path"
                      value={replyPath}
                      onChange={(e) => {
                        setReplyPath(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Sources field path (optional retrieved text)</span>
                    <input
                      type="text"
                      aria-label="Sources field path"
                      placeholder="e.g. debug.retrieved_chunks"
                      value={sourcesPath}
                      onChange={(e) => {
                        setSourcesPath(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Tool calls field path (optional agent tools)</span>
                    <input
                      type="text"
                      aria-label="Tool calls field path"
                      placeholder="e.g. debug.tool_calls"
                      value={toolCallsPath}
                      onChange={(e) => {
                        setToolCallsPath(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Stream path (optional, empty for none)</span>
                    <input
                      type="text"
                      aria-label="Stream path"
                      placeholder="e.g. choices.0.delta.content"
                      value={streamPath}
                      onChange={(e) => {
                        setStreamPath(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Stream end</span>
                    <select
                      aria-label="Stream end"
                      value={streamEnd}
                      onChange={(e) => {
                        setStreamEnd(e.target.value as "marker" | "close");
                        setDirty(true);
                      }}
                    >
                      <option value="marker">marker (default)</option>
                      <option value="close">close</option>
                    </select>
                  </label>
                  <label className="control-label">
                    <span>Timeout (seconds)</span>
                    <input
                      type="number"
                      aria-label="Timeout seconds"
                      min={1}
                      max={600}
                      value={timeoutS}
                      onChange={(e) => {
                        setTimeoutS(Number(e.target.value));
                        setDirty(true);
                      }}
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
                      onChange={(e) => {
                        setMaxParallel(Number(e.target.value));
                        setDirty(true);
                      }}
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
                      onChange={(e) => {
                        setRpm(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>
                      {operator
                        ? "Daily limit (blank = default: 100 a day, none on localhost)"
                        : `Daily limit (max ${NON_OPERATOR_MAX_DAILY_LIMIT} a day)`}
                    </span>
                    <input
                      type="number"
                      aria-label="Connection daily limit"
                      min={1}
                      max={operator ? undefined : NON_OPERATOR_MAX_DAILY_LIMIT}
                      value={dailyLimitText}
                      onChange={(e) => {
                        setDailyLimitText(e.target.value);
                        setDirty(true);
                      }}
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
                      onChange={(e) => {
                        setWriteEndpoint(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  <label className="control-label">
                    <span>Replace health URL (leave empty to keep)</span>
                    <input
                      type="text"
                      aria-label="Replace health URL"
                      placeholder="Kept if left empty"
                      value={writeHealthUrl}
                      onChange={(e) => {
                        setWriteHealthUrl(e.target.value);
                        setDirty(true);
                      }}
                    />
                  </label>
                  {operator && (
                    <label className="control-label">
                      <span>Replace key variable name (leave empty to keep)</span>
                      <input
                        type="text"
                        aria-label="Replace key variable name"
                        placeholder="Kept if left empty"
                        value={writeAuthEnvVar}
                        onChange={(e) => {
                          setWriteAuthEnvVar(e.target.value);
                          setDirty(true);
                        }}
                      />
                    </label>
                  )}
                </div>

                <label className="control-label">
                  <span>Extra headers (JSON object, never secrets)</span>
                  <textarea
                    aria-label="Extra headers"
                    rows={3}
                    className="seed-textarea mono"
                    value={headersText}
                    onChange={(e) => {
                      setHeadersText(e.target.value);
                      setDirty(true);
                    }}
                  />
                </label>

                <label className="control-label">
                  <span>
                    JSON body template (optional; use{" "}
                    <code>{"{{question}}"}</code>, <code>{"{{language}}"}</code>
                    , and <code>{"{{history}}"}</code>)
                  </span>
                  <span className="muted small-note">
                    Use <code>{"{{history}}"}</code> where earlier conversation
                    turns should be inserted (for conversation suites).
                  </span>
                  <textarea
                    aria-label="JSON body template"
                    rows={5}
                    className="seed-textarea mono"
                    placeholder='Leave empty for simple {"message", "language"}'
                    value={bodyText}
                    onChange={(e) => {
                      setBodyText(e.target.value);
                      setDirty(true);
                    }}
                  />
                </label>

                <div className="controls">
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={working}
                  >
                    {working ? "Saving & testing…" : "Save and test"}
                  </button>
                  {dirty && (
                    <span className="small-note muted">
                      Unsaved changes will be saved before testing.
                    </span>
                  )}
                </div>

                {settingsError && (
                  <div className="state-box state-error" role="alert">
                    {settingsError}
                  </div>
                )}

                {saveMessage && (
                  <div className="state-box state-info" role="status">
                    {saveMessage}
                  </div>
                )}

                {testResult && (
                  <div
                    ref={testResultRef}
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
                          : testResult.problem === "reply_too_large"
                            ? "Connection failed (reply too large — over 1 MB)"
                            : testResult.problem === "bad_stream"
                              ? "Connection failed (bad stream — cut off, error, or unreadable)"
                              : testResult.problem === "streamed_reply"
                                ? "Connection failed (streamed reply — set stream_path)"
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
                    {testResult.sources !== undefined &&
                      testResult.sources !== null && (
                        <p className="small-note" data-testid="test-sources-count">
                          {Array.isArray(testResult.sources)
                            ? testResult.sources.length
                            : testResult.sources}{" "}
                          retrieved texts found
                        </p>
                      )}
                    {testResult.answer && (
                      <div data-testid="connection-test-answer">
                        <strong className="small-note">What the app sent:</strong>
                        <pre className="json-block">{testResult.answer}</pre>
                      </div>
                    )}
                    {testResult.problem === "streamed_reply" && (
                      <div data-testid="stream-path-suggestion">
                        <p className="small-note">
                          This chatbot sends streamed replies piece by piece.
                          Set <strong>Stream path</strong> above (for example{" "}
                          <code>choices.0.delta.content</code>) and click{" "}
                          <strong>Save and test</strong>.
                        </p>
                      </div>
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
                                  setDirty(true);
                                  setSaveMessage(
                                    `Set reply field path to "${field}" (unsaved). Click Save and test to apply.`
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
              </form>
            </>
          ) : null}
        </div>
      )}
    </section>
  );
}
