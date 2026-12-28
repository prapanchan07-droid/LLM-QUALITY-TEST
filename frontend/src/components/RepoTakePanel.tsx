import { useMemo, useState } from "react";
import {
  ApiClient,
  ApiError,
  ConnectionTestResult,
  RepoSuggestions,
  RepoTakeRequest,
  RepoTakeResponse,
  formatApiError,
} from "../api";
import { parseAgentPackText } from "../utils/agentPack";
import { formatLocalTime } from "../utils/format";

interface RepoTakePanelProps {
  client: ApiClient;
  appId: string;
  suggestions: RepoSuggestions;
  hasPrivateItems: boolean;
  onRerunAnalysis: () => void;
}

function formatRequiredList(required: Array<string | string[]>): string {
  return required
    .map((item) => (Array.isArray(item) ? item.join(" | ") : item))
    .join("; ");
}

export function RepoTakePanel({
  client,
  appId,
  suggestions,
  hasPrivateItems,
  onRerunAnalysis,
}: RepoTakePanelProps) {
  // Nothing is picked beforehand.
  const [selectedFacts, setSelectedFacts] = useState<string[]>([]);
  const [selectedOffTopic, setSelectedOffTopic] = useState<string[]>([]);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);
  const [selectedConnectionKey, setSelectedConnectionKey] = useState<string>("");
  const [selectedAgentTools, setSelectedAgentTools] = useState<string[]>([]);

  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [retryAt, setRetryAt] = useState<string | null>(null);
  const [savedResult, setSavedResult] = useState<RepoTakeResponse | null>(null);

  const [agentPackText, setAgentPackText] = useState("");
  const [agentUploading, setAgentUploading] = useState(false);
  const [agentMessage, setAgentMessage] = useState<string | null>(null);
  const [agentError, setAgentError] = useState<string | null>(null);

  const [testingConn, setTestingConn] = useState(false);
  const [connTestResult, setConnTestResult] =
    useState<ConnectionTestResult | null>(null);
  const [connTestError, setConnTestError] = useState<string | null>(null);

  const chosenConnection = useMemo(
    () =>
      suggestions.connection.choices.find(
        (c) => c.key === selectedConnectionKey
      ) ?? null,
    [suggestions.connection.choices, selectedConnectionKey]
  );

  const totalPicked =
    selectedFacts.length +
    selectedOffTopic.length +
    selectedTools.length +
    (chosenConnection ? 1 : 0) +
    selectedAgentTools.length;

  function toggleItem(
    list: string[],
    setter: (next: string[]) => void,
    item: string
  ) {
    setter(
      list.includes(item) ? list.filter((x) => x !== item) : [...list, item]
    );
    setConfirming(false);
    setError(null);
    setConflict(false);
  }

  function buildPayload(): RepoTakeRequest {
    const payload: RepoTakeRequest = {
      url: suggestions.link,
      confirmed: true,
    };

    if (selectedFacts.length > 0) {
      payload.facts = selectedFacts.map((key) => {
        const f = suggestions.facts.find((item) => item.key === key);
        if (f && f.status === "differs" && f.current) {
          return {
            key,
            replaces: f.current.id,
            old_answer: f.current.answer,
          };
        }
        return { key };
      });
    }
    if (selectedOffTopic.length > 0) {
      payload.off_topic_questions = selectedOffTopic;
    }
    if (selectedTools.length > 0) {
      payload.tools = selectedTools;
    }
    if (chosenConnection) {
      payload.connection = {
        key: chosenConnection.key,
        old_message_field: suggestions.connection.current.message_field,
        old_reply_path: suggestions.connection.current.reply_path,
      };
    }
    if (selectedAgentTools.length > 0) {
      payload.agent_pack = selectedAgentTools;
    }
    return payload;
  }

  async function handleConfirmSave() {
    if (saving || totalPicked === 0) return;
    setSaving(true);
    setError(null);
    setConflict(false);
    setRetryAt(null);
    setSavedResult(null);
    setConnTestResult(null);
    setConnTestError(null);
    setAgentMessage(null);
    setAgentError(null);
    try {
      const resp = await client.takeRepoFindings(appId, buildPayload());
      setSavedResult(resp);
      setConfirming(false);
      if (resp.agent_pack) {
        setAgentPackText(JSON.stringify(resp.agent_pack, null, 2));
      }
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
      }
      if (err instanceof ApiError && err.status === 429 && err.retryAt) {
        setRetryAt(err.retryAt);
      }
      setError(formatApiError(err, "Failed to save selected findings"));
    } finally {
      setSaving(false);
    }
  }

  async function handleTestConnection() {
    setTestingConn(true);
    setConnTestError(null);
    setConnTestResult(null);
    try {
      const res = await client.testAppConnection(appId, {
        message: "Hello",
        language: "en",
      });
      setConnTestResult(res);
    } catch (err: unknown) {
      setConnTestError(formatApiError(err, "Connection test failed"));
    } finally {
      setTestingConn(false);
    }
  }

  async function handleUploadAgentPack() {
    setAgentError(null);
    setAgentMessage(null);
    if (!agentPackText.trim()) {
      setAgentError("Enter or edit the draft agent pack first.");
      return;
    }
    setAgentUploading(true);
    try {
      const parsed = parseAgentPackText(agentPackText);
      const created = await client.createAgentSuite(appId, parsed);
      setAgentMessage(
        `Created agent suite ${created.suite_id} with ${created.cases} case(s).`
      );
    } catch (err: unknown) {
      setAgentError(formatApiError(err, "Failed to create agent suite"));
    } finally {
      setAgentUploading(false);
    }
  }

  const pickedDiffFacts = suggestions.facts.filter(
    (f) => selectedFacts.includes(f.key) && f.status === "differs" && f.current
  );

  return (
    <div
      className="summary-card"
      data-testid="repo-take-panel"
      style={{ marginBottom: 0 }}
    >
      <h3 style={{ marginTop: 0 }}>Take selected findings over</h3>
      <p className="muted small-note" style={{ marginTop: 0 }}>
        Nothing is picked beforehand. Saving re-reads the repository at the
        shown commit (counts as 1 of your 10 analyses a day). Addresses, keys,
        headers, and private phrases are never saved.
      </p>

      {hasPrivateItems && (
        <div
          className="warnings-box"
          role="note"
          data-testid="repo-take-private-reminder"
          style={{ marginBottom: "0.75rem" }}
        >
          <strong>Private phrases are never taken over.</strong> Type the
          private texts on the <strong>Profile</strong> screen, or no suite
          checks them.
        </div>
      )}

      {/* Facts */}
      {suggestions.facts.length > 0 && (
        <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
          <legend>Facts ({suggestions.facts.length})</legend>
          <div style={{ display: "grid", gap: "0.5rem" }}>
            {suggestions.facts.map((fact) => {
              const isSame = fact.status === "same";
              const isDiff = fact.status === "differs" && Boolean(fact.current);
              const checked = selectedFacts.includes(fact.key);
              return (
                <div
                  key={fact.key}
                  className="take-item"
                  data-testid={`take-fact-${fact.key}`}
                >
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      disabled={isSame || saving}
                      checked={checked}
                      onChange={() =>
                        toggleItem(selectedFacts, setSelectedFacts, fact.key)
                      }
                    />
                    <span>
                      <strong>{fact.question}</strong>{" "}
                      <span className="mono muted">
                        ({fact.language}, {fact.file})
                      </span>{" "}
                      <span
                        className={`badge ${
                          isSame
                            ? "badge-completed"
                            : isDiff
                            ? "badge-incomplete"
                            : "badge-pending"
                        }`}
                      >
                        {isSame ? "same — no action needed" : fact.status}
                      </span>
                    </span>
                  </label>

                  {isDiff && fact.current ? (
                    <div
                      className="diff-grid"
                      data-testid={`take-fact-diff-${fact.key}`}
                    >
                      <div className="diff-box">
                        <strong className="small-note">Old (saved)</strong>
                        <p className="small-note">{fact.current.answer}</p>
                        {fact.current.required.length > 0 && (
                          <p className="mono small-note muted">
                            Required: {formatRequiredList(fact.current.required)}
                          </p>
                        )}
                      </div>
                      <div className="diff-box diff-new">
                        <strong className="small-note">New (repository)</strong>
                        <p className="small-note">{fact.answer}</p>
                        {fact.required.length > 0 && (
                          <p className="mono small-note muted">
                            Required: {formatRequiredList(fact.required)}
                          </p>
                        )}
                      </div>
                    </div>
                  ) : (
                    !isSame && (
                      <p
                        className="small-note muted"
                        style={{ margin: "0.2rem 0 0 1.5rem" }}
                      >
                        {fact.answer}
                      </p>
                    )
                  )}
                </div>
              );
            })}
          </div>
        </fieldset>
      )}

      {/* Off-topic questions */}
      {suggestions.off_topic_questions.length > 0 && (
        <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
          <legend>
            Off-topic questions ({suggestions.off_topic_questions.length})
          </legend>
          <div style={{ display: "grid", gap: "0.4rem" }}>
            {suggestions.off_topic_questions.map((q) => (
              <label key={q.key} className="checkbox-label">
                <input
                  type="checkbox"
                  disabled={q.in_profile || saving}
                  checked={selectedOffTopic.includes(q.key)}
                  onChange={() =>
                    toggleItem(selectedOffTopic, setSelectedOffTopic, q.key)
                  }
                />
                <span>
                  {q.text}{" "}
                  <span className="mono muted">({q.file})</span>
                  {q.in_profile && (
                    <>
                      {" "}
                      <span className="badge badge-completed">in profile</span>
                    </>
                  )}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {/* Documents without facts */}
      {suggestions.documents_without_facts.length > 0 && (
        <div style={{ marginBottom: "0.75rem" }}>
          <strong className="small-note">Documents without facts</strong>
          <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
            {suggestions.documents_without_facts.map((d, idx) => (
              <li key={`dwf-${idx}`} className="small-note">
                <span className="mono">{d.file}</span>: {d.why}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Tools */}
      {suggestions.tools.length > 0 && (
        <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
          <legend>Tools to save in profile ({suggestions.tools.length})</legend>
          <div style={{ display: "grid", gap: "0.4rem" }}>
            {suggestions.tools.map((t) => (
              <div key={t.name} className="take-tool-row">
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    disabled={t.in_profile || saving}
                    checked={selectedTools.includes(t.name)}
                    onChange={() =>
                      toggleItem(selectedTools, setSelectedTools, t.name)
                    }
                  />
                  <span className="mono">{t.name}</span>{" "}
                  <span className="small-note muted">
                    ({t.changes ? "changes data" : "read-only"},{" "}
                    {t.asks_first ? "asks first" : "does not clearly ask first"})
                  </span>
                  {t.in_profile && (
                    <>
                      {" "}
                      <span className="badge badge-completed">in profile</span>
                    </>
                  )}
                </label>
                {t.changes && (
                  <label
                    className="checkbox-label small-note"
                    style={{ marginLeft: "1.5rem" }}
                  >
                    <input
                      type="checkbox"
                      disabled={saving}
                      checked={selectedAgentTools.includes(t.name)}
                      onChange={() =>
                        toggleItem(
                          selectedAgentTools,
                          setSelectedAgentTools,
                          t.name
                        )
                      }
                    />
                    <span>Include in draft agent pack (not saved yet)</span>
                  </label>
                )}
              </div>
            ))}
          </div>
        </fieldset>
      )}

      {/* Connection choice */}
      {suggestions.connection.choices.length > 0 && (
        <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
          <legend>Connection fields (optional)</legend>
          {suggestions.connection.current.own_template && (
            <p
              className="small-note muted"
              data-testid="own-template-note"
              style={{ margin: "0 0 0.5rem" }}
            >
              This app has its own message template, so only the reply path
              changes.
            </p>
          )}
          <div style={{ display: "grid", gap: "0.4rem" }}>
            <label className="checkbox-label">
              <input
                type="radio"
                name="repo-connection-choice"
                checked={selectedConnectionKey === ""}
                onChange={() => {
                  setSelectedConnectionKey("");
                  setConfirming(false);
                }}
              />
              <span>Do not change connection settings</span>
            </label>
            {suggestions.connection.choices.map((c) => (
              <label key={c.key} className="checkbox-label">
                <input
                  type="radio"
                  name="repo-connection-choice"
                  checked={selectedConnectionKey === c.key}
                  onChange={() => {
                    setSelectedConnectionKey(c.key);
                    setConfirming(false);
                  }}
                />
                <span className="mono">
                  {c.method} {c.path} ({c.file}:{c.line})
                </span>
              </label>
            ))}
          </div>

          {chosenConnection && (
            <div
              className="diff-grid"
              data-testid="connection-diff"
              style={{ marginTop: "0.5rem" }}
            >
              <div className="diff-box">
                <strong className="small-note">Old (current)</strong>
                {!suggestions.connection.current.own_template && (
                  <p className="mono small-note">
                    message_field:{" "}
                    {suggestions.connection.current.message_field ?? "—"}
                  </p>
                )}
                <p className="mono small-note">
                  reply_path:{" "}
                  {suggestions.connection.current.reply_path ?? "—"}
                </p>
              </div>
              <div className="diff-box diff-new">
                <strong className="small-note">New (repository)</strong>
                {!suggestions.connection.current.own_template && (
                  <p className="mono small-note">
                    message_field: {chosenConnection.message_field ?? "—"}
                  </p>
                )}
                <p className="mono small-note">
                  reply_path: {chosenConnection.reply_path ?? "—"}
                </p>
              </div>
            </div>
          )}
        </fieldset>
      )}

      {/* Actions */}
      {!confirming ? (
        <div className="controls">
          <button
            type="button"
            className="btn-primary"
            disabled={totalPicked === 0 || saving}
            onClick={() => {
              setConfirming(true);
              setError(null);
            }}
          >
            Review &amp; save selected ({totalPicked})
          </button>
        </div>
      ) : (
        <div
          className="warnings-box"
          role="region"
          aria-label="Confirm selected findings"
          data-testid="repo-take-confirm"
          style={{ marginTop: "0.5rem" }}
        >
          <strong>Confirm what will be saved:</strong>
          <ul>
            {selectedFacts.length > 0 && (
              <li>
                {selectedFacts.length} fact(s) (
                {pickedDiffFacts.length} replacing an existing fact)
              </li>
            )}
            {selectedOffTopic.length > 0 && (
              <li>{selectedOffTopic.length} off-topic question(s)</li>
            )}
            {selectedTools.length > 0 && (
              <li>Tools: {selectedTools.join(", ")}</li>
            )}
            {chosenConnection && (
              <li>
                Connection fields from {chosenConnection.method}{" "}
                {chosenConnection.path}
              </li>
            )}
            {selectedAgentTools.length > 0 && (
              <li>
                Generate draft agent pack for: {selectedAgentTools.join(", ")}{" "}
                (returned to edit, not saved)
              </li>
            )}
          </ul>
          <div className="controls" style={{ marginTop: "0.6rem", marginBottom: 0 }}>
            <button
              type="button"
              className="btn-primary"
              disabled={saving}
              onClick={handleConfirmSave}
            >
              {saving ? "Saving…" : "Confirm and save"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={saving}
              onClick={() => setConfirming(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          className="state-box state-error"
          role="alert"
          data-testid="repo-take-error"
          style={{ marginTop: "0.75rem" }}
        >
          <div>{error}</div>
          {retryAt && (
            <div className="small-note">
              Try again after: <strong>{formatLocalTime(retryAt)}</strong>
            </div>
          )}
          {conflict && (
            <div style={{ marginTop: "0.5rem" }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={onRerunAnalysis}
              >
                Run analysis again
              </button>
            </div>
          )}
        </div>
      )}

      {savedResult && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="repo-take-saved"
          style={{ marginTop: "0.75rem", textAlign: "left" }}
        >
          <strong>Saved.</strong> Facts added: {savedResult.saved.facts_added},
          replaced: {savedResult.saved.facts_replaced}, off-topic added:{" "}
          {savedResult.saved.off_topic_questions_added}, tools added:{" "}
          {savedResult.saved.tools_added.length}. Analyses left today:{" "}
          {savedResult.analyses_left_today}.
          {savedResult.saved.connection && (
            <div style={{ marginTop: "0.5rem" }}>
              <span>Connection settings were updated. </span>
              <button
                type="button"
                className="btn-secondary"
                disabled={testingConn}
                onClick={handleTestConnection}
              >
                {testingConn ? "Testing…" : "Test connection"}
              </button>
            </div>
          )}
          {connTestError && (
            <div className="text-error small-note" style={{ marginTop: "0.35rem" }}>
              {connTestError}
            </div>
          )}
          {connTestResult && (
            <div
              className="small-note"
              data-testid="repo-take-conn-result"
              style={{ marginTop: "0.35rem" }}
            >
              <strong>
                {connTestResult.ok ? "Connection OK" : "Connection failed"}
              </strong>
              : {connTestResult.message}
            </div>
          )}
        </div>
      )}

      {savedResult?.agent_pack && (
        <div
          className="compare-section"
          data-testid="repo-take-agent-pack"
        >
          <h4 style={{ marginBottom: "0.25rem" }}>
            Draft agent pack (not saved yet)
          </h4>
          <p className="muted small-note" style={{ marginTop: 0 }}>
            Edit every message that starts with <code>EDIT THIS</code>, then
            upload it to create an agent suite.
          </p>
          <textarea
            aria-label="Draft agent pack"
            className="seed-textarea mono"
            rows={8}
            value={agentPackText}
            onChange={(e) => setAgentPackText(e.target.value)}
          />
          <div className="controls" style={{ marginTop: "0.5rem" }}>
            <button
              type="button"
              className="btn-primary"
              disabled={agentUploading}
              onClick={handleUploadAgentPack}
            >
              {agentUploading ? "Uploading…" : "Create agent suite"}
            </button>
          </div>
          {agentError && (
            <div className="state-box state-error" role="alert">
              {agentError}
            </div>
          )}
          {agentMessage && (
            <div className="state-box state-info" role="status">
              {agentMessage}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
