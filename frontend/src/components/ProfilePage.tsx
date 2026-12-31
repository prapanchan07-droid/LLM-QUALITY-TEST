import { ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiClient,
  AppFact,
  AppListItem,
  AppProfile,
  EstimateResponse,
  formatApiError,
} from "../api";
import { pickDefaultAppId } from "../utils/format";

interface ProfilePageProps {
  client: ApiClient;
  operator?: boolean;
  active?: boolean;
  onGoToGenerate?: () => void;
}

const POLL_INTERVAL_MS = 5000;
const MAX_FILES = 20;
const MAX_FILE_BYTES = 5 * 1024 * 1024;

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = typeof reader.result === "string" ? reader.result : "";
      const comma = res.indexOf(",");
      resolve(comma >= 0 ? res.slice(comma + 1) : res);
    };
    reader.onerror = () => reject(new Error(`Could not read ${file.name}`));
    reader.readAsDataURL(file);
  });
}

function formatRequiredInput(required: Array<string | string[]>): string {
  return required
    .map((item) => (Array.isArray(item) ? item.join(" | ") : item))
    .join("; ");
}

function parseRequiredInput(raw: string): Array<string | string[]> {
  return raw
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const alts = part
        .split("|")
        .map((a) => a.trim())
        .filter(Boolean);
      return alts.length > 1 ? alts : alts[0];
    });
}

function FactRow({
  fact,
  onConfirm,
  onSave,
  onDelete,
}: {
  fact: AppFact;
  onConfirm: (fact: AppFact) => Promise<void>;
  onSave: (
    fact: AppFact,
    patch: {
      question: string;
      answer: string;
      required: Array<string | string[]>;
    }
  ) => Promise<void>;
  onDelete: (fact: AppFact) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [question, setQuestion] = useState(fact.question);
  const [answer, setAnswer] = useState(fact.answer);
  const [requiredText, setRequiredText] = useState(
    formatRequiredInput(fact.required)
  );
  const [quickValue, setQuickValue] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setQuestion(fact.question);
    setAnswer(fact.answer);
    setRequiredText(formatRequiredInput(fact.required));
  }, [fact]);

  const needsValue =
    Boolean(fact.problem) &&
    fact.problem!.toLowerCase().includes("no value") &&
    fact.required.length === 0;

  async function handleQuickAdd() {
    const val = quickValue.trim();
    if (!val) return;
    setBusy(true);
    try {
      await onSave(fact, {
        question: fact.question,
        answer: fact.answer,
        required: parseRequiredInput(val),
      });
      setQuickValue("");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEdit() {
    setBusy(true);
    try {
      await onSave(fact, {
        question: question.trim(),
        answer: answer.trim(),
        required: parseRequiredInput(requiredText),
      });
      setEditing(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className={`summary-card ${fact.problem ? "row-error" : ""}`}
      data-testid={`fact-card-${fact.id}`}
      style={{ marginBottom: "0.75rem" }}
    >
      <div className="verdict-banner-head">
        <div>
          {fact.confirmed ? (
            <span className="badge badge-completed">confirmed</span>
          ) : (
            <span className="badge badge-incomplete">not confirmed</span>
          )}{" "}
          {fact.problem && (
            <span
              className="badge badge-failed"
              data-testid={`fact-problem-${fact.id}`}
            >
              problem: {fact.problem}
            </span>
          )}{" "}
          <span className="mono muted small-note">{fact.language}</span>
          {fact.source?.name && (
            <span className="muted small-note"> • {fact.source.name}</span>
          )}
        </div>
        <div className="controls" style={{ margin: 0 }}>
          {!fact.confirmed && (
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await onConfirm(fact);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Confirm
            </button>
          )}
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={() => setEditing((v) => !v)}
          >
            {editing ? "Cancel" : "Change"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onDelete(fact);
              } finally {
                setBusy(false);
              }
            }}
          >
            Delete
          </button>
        </div>
      </div>

      {editing ? (
        <div className="gen-form" style={{ marginTop: "0.5rem" }}>
          <label className="control-label">
            <span>Question</span>
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
          </label>
          <label className="control-label">
            <span>Answer</span>
            <textarea
              rows={2}
              className="seed-textarea"
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
            />
          </label>
          <label className="control-label">
            <span>
              Required values (separate with <code>;</code>, alternatives with{" "}
              <code>|</code>)
            </span>
            <input
              type="text"
              value={requiredText}
              onChange={(e) => setRequiredText(e.target.value)}
            />
          </label>
          <div>
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={handleSaveEdit}
            >
              Save fact
            </button>
          </div>
        </div>
      ) : (
        <div style={{ marginTop: "0.4rem" }}>
          <div>
            <strong>Q:</strong> {fact.question}
          </div>
          <div>
            <strong>A:</strong> {fact.answer}
          </div>
          <div>
            <strong>Required:</strong>{" "}
            {fact.required.length > 0 ? (
              <span className="mono">
                {fact.required
                  .map((r) => (Array.isArray(r) ? r.join(" or ") : r))
                  .join(", ")}
              </span>
            ) : (
              <span className="muted">none</span>
            )}
          </div>
        </div>
      )}

      {fact.sentence && (
        <p className="muted small-note" style={{ marginTop: "0.35rem" }}>
          <strong>Source sentence:</strong> “{fact.sentence}”
        </p>
      )}

      {needsValue && !editing && (
        <div
          className="controls"
          style={{ marginTop: "0.5rem" }}
          data-testid={`quick-value-${fact.id}`}
        >
          <input
            type="text"
            aria-label={`Add missing value for ${fact.question}`}
            placeholder="Add missing required value (e.g. 30 days)"
            value={quickValue}
            onChange={(e) => setQuickValue(e.target.value)}
          />
          <button
            type="button"
            className="btn-secondary"
            disabled={busy || !quickValue.trim()}
            onClick={handleQuickAdd}
          >
            Add value
          </button>
          {!busy && !quickValue.trim() && (
            <span className="muted small-note">Enter a value first.</span>
          )}
        </div>
      )}
    </div>
  );
}

export function ProfilePage({
  client,
  operator = true,
  active = true,
  onGoToGenerate,
}: ProfilePageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [appId, setAppId] = useState("");
  const [profile, setProfile] = useState<AppProfile | null>(null);
  const [loadingApps, setLoadingApps] = useState(true);
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [leftOut, setLeftOut] = useState<
    Array<{ id: string; question: string; problem: string }>
  >([]);

  // Draft form
  const [files, setFiles] = useState<File[]>([]);
  const [systemPrompt, setSystemPrompt] = useState("");
  const [toolsText, setToolsText] = useState("");
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [discoveryEstimate, setDiscoveryEstimate] =
    useState<EstimateResponse | null>(null);

  // About form
  const [purpose, setPurpose] = useState("");
  const [users, setUsers] = useState("");
  const [languagesText, setLanguagesText] = useState("");
  const [offTopic, setOffTopic] = useState("refuse");
  const [newSecretPhrase, setNewSecretPhrase] = useState("");
  const [showAddFact, setShowAddFact] = useState(false);
  const [newFactQuestion, setNewFactQuestion] = useState("");
  const [newFactAnswer, setNewFactAnswer] = useState("");
  const [newFactRequired, setNewFactRequired] = useState("");
  const [newFactLanguage, setNewFactLanguage] = useState("");
  const [newFactConfirmed, setNewFactConfirmed] = useState(true);
  const [addingFact, setAddingFact] = useState(false);
  const [addFactError, setAddFactError] = useState<string | null>(null);
  const [savingAbout, setSavingAbout] = useState(false);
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
    setProfile(null);
    setLeftOut([]);
    setNotice(null);
    setFiles([]);
    setSystemPrompt("");
    setToolsText("");
    setAllowExternalLlm(false);
    setDiscoveryEstimate(null);
    setPurpose("");
    setUsers("");
    setLanguagesText("");
    setOffTopic("refuse");
    setNewSecretPhrase("");
    setShowAddFact(false);
    setNewFactQuestion("");
    setNewFactAnswer("");
    setNewFactRequired("");
    setNewFactLanguage("");
    setAddFactError(null);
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
              "The previously selected app is no longer in the list. Its unsaved drafts were cleared so they cannot be saved to another app."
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
          "The previously selected app is no longer in the list. Its unsaved drafts were cleared so they cannot be saved to another app."
        );
        return list[0].id;
      });
    } catch {
      // Keep existing app list and edits intact if background refresh fails.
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

  const hydrateAbout = useCallback((p: AppProfile) => {
    setPurpose(p.about.purpose ?? "");
    setUsers(p.about.users ?? "");
    setLanguagesText((p.about.languages ?? []).join(", "));
    setOffTopic(p.about.off_topic || "refuse");
  }, []);

  const loadProfile = useCallback(
    async (targetAppId: string) => {
      if (!targetAppId) {
        setProfile(null);
        return;
      }
      setLoadingProfile(true);
      setError(null);
      try {
        const p = await client.getAppProfile(targetAppId);
        setProfile(p);
        hydrateAbout(p);
      } catch (err: unknown) {
        setError(formatApiError(err, "Failed to load app profile"));
        setProfile(null);
      } finally {
        setLoadingProfile(false);
      }
    },
    [client, hydrateAbout]
  );

  useEffect(() => {
    if (!appId) return;
    setLeftOut([]);
    setNotice(null);
    loadProfile(appId);
    client
      .getEstimate({ app_id: appId, discovery: true })
      .then((est) => setDiscoveryEstimate(est))
      .catch(() => setDiscoveryEstimate(null));
  }, [client, appId, loadProfile]);

  const isDraftRunning = profile?.draft?.status === "running";

  useEffect(() => {
    if (!appId || !isDraftRunning) return;
    let active = true;
    const timer = window.setInterval(() => {
      client
        .getAppProfile(appId)
        .then((p) => {
          if (active) {
            setProfile(p);
            hydrateAbout(p);
          }
        })
        .catch(() => {
          // Keep polling on transient errors.
        });
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [client, appId, isDraftRunning, hydrateAbout]);

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(e.target.files ?? []);
    if (selected.length > MAX_FILES) {
      setError(`You can upload at most ${MAX_FILES} files at a time.`);
      return;
    }
    const tooLarge = selected.find((f) => f.size > MAX_FILE_BYTES);
    if (tooLarge) {
      setError(`${tooLarge.name} is larger than 5 MB.`);
      return;
    }
    setError(null);
    setFiles(selected);
  }

  async function handleAddFact(e: FormEvent) {
    e.preventDefault();
    if (!appId) return;
    const question = newFactQuestion.trim();
    const answer = newFactAnswer.trim();
    if (!question || !answer) {
      setAddFactError("Enter both a question and an answer.");
      return;
    }
    setAddingFact(true);
    setAddFactError(null);
    setNotice(null);
    try {
      const required = newFactRequired.trim()
        ? parseRequiredInput(newFactRequired)
        : undefined;
      await client.addAppFact(appId, {
        question,
        answer,
        ...(required && required.length > 0 ? { required } : {}),
        ...(newFactLanguage ? { language: newFactLanguage } : {}),
        confirmed: newFactConfirmed,
      });
      setNewFactQuestion("");
      setNewFactAnswer("");
      setNewFactRequired("");
      setNewFactLanguage("");
      setNewFactConfirmed(true);
      setShowAddFact(false);
      setNotice("Added fact.");
      await loadProfile(appId);
    } catch (err: unknown) {
      setAddFactError(formatApiError(err, "Failed to add fact"));
    } finally {
      setAddingFact(false);
    }
  }

  async function handleStartDraft(e: FormEvent) {
    e.preventDefault();
    if (!appId) return;
    setError(null);
    setNotice(null);
    setLeftOut([]);
    setDrafting(true);
    try {
      const documents = await Promise.all(
        files.map(async (f) => ({
          name: f.name,
          content_base64: await fileToBase64(f),
        }))
      );
      await client.draftAppProfile(appId, {
        documents: documents.length > 0 ? documents : undefined,
        system_prompt: systemPrompt.trim() || undefined,
        tools: toolsText.trim() || undefined,
        allow_external_llm: operator ? allowExternalLlm : false,
      });
      setNotice("Draft started. Polling every 5 seconds until it finishes.");
      await loadProfile(appId);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to start draft"));
    } finally {
      setDrafting(false);
    }
  }

  async function handleConfirmAll() {
    if (!appId) return;
    setError(null);
    setNotice(null);
    try {
      const resp = await client.confirmAppProfile(appId, { facts: "all" });
      setLeftOut(resp.left_out ?? []);
      setNotice(
        `Confirmed ${resp.confirmed} fact(s)${
          resp.left_out && resp.left_out.length > 0
            ? `; ${resp.left_out.length} left out because they have a problem.`
            : "."
        }`
      );
      await loadProfile(appId);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to confirm facts"));
    }
  }

  async function handleTakeSuggestions() {
    if (!appId) return;
    setError(null);
    try {
      await client.confirmAppProfile(appId, { about: true });
      setNotice("Took over suggested chatbot details.");
      await loadProfile(appId);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to apply suggestions"));
    }
  }

  async function handleAddSecretPhrase() {
    const val = newSecretPhrase.trim();
    if (!appId || !profile || !val) return;
    const current = profile.about.secret_phrases ?? [];
    if (current.includes(val)) {
      setNewSecretPhrase("");
      return;
    }
    setSavingAbout(true);
    setError(null);
    try {
      const updated = await client.updateAppProfile(appId, {
        secret_phrases: [...current, val],
      });
      setProfile(updated);
      hydrateAbout(updated);
      setNewSecretPhrase("");
      setNotice("Added secret phrase.");
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to add secret phrase"));
    } finally {
      setSavingAbout(false);
    }
  }

  async function handleRemoveSecretPhrase(phrase: string) {
    if (!appId || !profile) return;
    const next = (profile.about.secret_phrases ?? []).filter(
      (p) => p !== phrase
    );
    setSavingAbout(true);
    setError(null);
    try {
      const updated = await client.updateAppProfile(appId, {
        secret_phrases: next,
      });
      setProfile(updated);
      hydrateAbout(updated);
      setNotice("Removed secret phrase.");
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to remove secret phrase"));
    } finally {
      setSavingAbout(false);
    }
  }

  async function handleSaveAbout(e: FormEvent) {
    e.preventDefault();
    if (!appId) return;
    setSavingAbout(true);
    setError(null);
    try {
      const updated = await client.updateAppProfile(appId, {
        purpose: purpose.trim(),
        users: users.trim(),
        languages: languagesText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        off_topic: offTopic,
      });
      setProfile(updated);
      hydrateAbout(updated);
      setNotice("Saved chatbot details.");
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to save chatbot details"));
    } finally {
      setSavingAbout(false);
    }
  }

  const sortedFacts = useMemo(() => {
    if (!profile) return [];
    return [...profile.facts].sort((a, b) => {
      const ap = a.problem ? 0 : 1;
      const bp = b.problem ? 0 : 1;
      if (ap !== bp) return ap - bp;
      const ac = a.confirmed ? 1 : 0;
      const bc = b.confirmed ? 1 : 0;
      return ac - bc;
    });
  }, [profile]);

  const totalFacts = profile?.facts.length ?? 0;
  const confirmedCount = profile?.counts.confirmed ?? 0;
  const unconfirmedCount = profile?.counts.unconfirmed ?? 0;
  const currentStep = totalFacts === 0 ? 1 : confirmedCount === 0 ? 2 : 3;

  return (
    <section className="panel" aria-labelledby="profile-heading">
      <div className="panel-header">
        <div>
          <h2 id="profile-heading">App Profile</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Upload a policy document or draft facts,
            fix any problems shown first, confirm the facts, then go to{" "}
            <strong>Generate suite</strong>.
          </p>
          <p className="legend-note" data-testid="confirm-explanation">
            Only confirmed facts can make a reply wrong. For the others, the
            test only checks that the chatbot gives the same answer each time.
          </p>
        </div>
      </div>

      {/* Guided 3-step bar */}
      <div
        className="controls"
        data-testid="profile-stepper"
        style={{ marginBottom: "1rem" }}
      >
        <span
          className={`badge ${
            currentStep === 1 ? "badge-running" : "badge-completed"
          }`}
        >
          1. Give a document or ask the chatbot
        </span>
        <span className="muted">→</span>
        <span
          className={`badge ${
            currentStep === 2
              ? "badge-running"
              : currentStep > 2
              ? "badge-completed"
              : "badge-pending"
          }`}
        >
          2. Read and confirm the facts
        </span>
        <span className="muted">→</span>
        <span
          className={`badge ${
            currentStep === 3 ? "badge-running" : "badge-pending"
          }`}
        >
          3. Make the suite
        </span>
        {currentStep === 3 && onGoToGenerate && (
          <button
            type="button"
            className="btn-secondary"
            onClick={onGoToGenerate}
          >
            Go to Generate suite →
          </button>
        )}
      </div>

      <div className="controls">
        <label className="control-label">
          <span>App</span>
          <select
            aria-label="Profile app"
            value={appId}
            disabled={loadingApps}
            onChange={(e) => setAppId(e.target.value)}
          >
            {apps.length === 0 && <option value="">No apps</option>}
            {apps.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      {appRemovedNote && (
        <div
          className="state-box state-info small-note"
          role="status"
          data-testid="profile-app-removed-note"
        >
          {appRemovedNote}
        </div>
      )}
      {error && (
        <div className="state-box state-error" role="alert">
          {error}
        </div>
      )}

      {notice && (
        <div className="state-box state-info" role="status">
          {notice}
        </div>
      )}

      {loadingProfile && <div className="state-box">Loading profile…</div>}

      {!loadingProfile && appId && (
        <>
          {/* Step 1: Draft */}
          <div className="compare-section" data-testid="profile-step-1">
            <h3>Step 1: Draft facts from documents or ask the chatbot</h3>
            <div
              className="warnings-box"
              role="note"
              data-testid="profile-privacy-warning"
            >
              Only synthetic or public documents. They go to a free-tier LLM
              provider that may keep them.
            </div>
            <form className="gen-form" onSubmit={handleStartDraft}>
              <label className="control-label">
                <span>
                  Upload documents (up to 20 files: TXT, Markdown, PDF, DOCX,
                  max 5 MB each)
                </span>
                <input
                  type="file"
                  aria-label="Upload documents"
                  multiple
                  accept=".txt,.md,.pdf,.docx"
                  onChange={handleFileChange}
                />
                {files.length > 0 && (
                  <span className="muted small-note">
                    Selected: {files.map((f) => f.name).join(", ")}
                  </span>
                )}
              </label>
              <label className="control-label">
                <span>System prompt (optional)</span>
                <textarea
                  aria-label="System prompt"
                  rows={3}
                  className="seed-textarea mono"
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                />
              </label>
              <label className="control-label">
                <span>Tool descriptions (optional)</span>
                <textarea
                  aria-label="Tool descriptions"
                  rows={3}
                  className="seed-textarea mono"
                  placeholder="OpenAI/Anthropic/MCP JSON or lines like: name: what it does"
                  value={toolsText}
                  onChange={(e) => setToolsText(e.target.value)}
                />
              </label>
              {operator && (
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={allowExternalLlm}
                    onChange={(e) => setAllowExternalLlm(e.target.checked)}
                  />
                  <span>
                    Allow external AI provider (not needed when uploading a facts/seed
                    file)
                  </span>
                </label>
              )}

              {discoveryEstimate && (
                <p
                  className="muted small-note"
                  data-testid="discovery-estimate"
                >
                  Without a document, asking the chatbot needs up to{" "}
                  <strong>{discoveryEstimate.messages}</strong> message(s)
                  {discoveryEstimate.left_today !== null
                    ? ` (${discoveryEstimate.left_today} left today)`
                    : " (no daily limit)"}
                  .
                </p>
              )}

              <div>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={drafting || isDraftRunning}
                >
                  {isDraftRunning
                    ? "Drafting… (usually 1–2 min)"
                    : drafting
                    ? "Starting…"
                    : files.length > 0 || systemPrompt.trim() || toolsText.trim()
                    ? "Draft from documents"
                    : "Ask the chatbot"}
                </button>
              </div>
            </form>

            {profile?.draft && (
              <div
                className="meta-notes"
                data-testid="profile-draft-status"
                style={{ marginTop: "0.75rem" }}
              >
                <p>
                  <strong>Draft status:</strong>{" "}
                  <span
                    className={`badge ${
                      profile.draft.status === "failed"
                        ? "badge-failed"
                        : profile.draft.status === "running"
                        ? "badge-running"
                        : "badge-completed"
                    }`}
                  >
                    {profile.draft.status}
                  </span>
                </p>
                {profile.draft.error && (
                  <p className="text-error">{profile.draft.error}</p>
                )}
                {profile.draft.report?.incomplete && (
                  <p className="text-warn">
                    <strong>Incomplete:</strong>{" "}
                    {profile.draft.report.incomplete}
                  </p>
                )}
                {profile.draft.report?.warnings &&
                  profile.draft.report.warnings.length > 0 && (
                    <ul>
                      {profile.draft.report.warnings.map((w, i) => (
                        <li key={`${i}-${w}`} className="small-note">
                          {w}
                        </li>
                      ))}
                    </ul>
                  )}
                {profile.draft.report?.dropped &&
                  profile.draft.report.dropped.length > 0 && (
                    <details className="small-note">
                      <summary>
                        Dropped facts ({profile.draft.report.dropped.length})
                      </summary>
                      <ul>
                        {profile.draft.report.dropped.map((d, i) => (
                          <li key={`drop-${i}`}>
                            <strong>{d.question}</strong> — {d.why}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
              </div>
            )}
          </div>

          {/* About the chatbot & suggestions */}
          {profile && (
            <div className="compare-section" data-testid="profile-about">
              <h3>About the chatbot</h3>
              {profile.draft?.suggestions &&
                Object.keys(profile.draft.suggestions).length > 0 && (() => {
                  const s = profile.draft.suggestions;
                  const savedSecrets = new Set(
                    profile.about.secret_phrases ?? []
                  );
                  const unprotected = (s.secret_phrases ?? []).filter(
                    (p) => !savedSecrets.has(p)
                  );
                  return (
                    <div
                      className="state-box state-info"
                      data-testid="profile-suggestions"
                      style={{ marginBottom: "0.75rem", textAlign: "left" }}
                    >
                      <strong>Suggested details from draft:</strong>
                      <ul className="small-note" style={{ margin: "0.4rem 0" }}>
                        {s.purpose && (
                          <li>
                            <strong>Purpose:</strong> {s.purpose}
                          </li>
                        )}
                        {s.users && (
                          <li>
                            <strong>Users:</strong> {s.users}
                          </li>
                        )}
                        {s.languages && s.languages.length > 0 && (
                          <li>
                            <strong>Languages:</strong>{" "}
                            {s.languages.join(", ")}
                          </li>
                        )}
                        {s.allowed_topics && s.allowed_topics.length > 0 && (
                          <li>
                            <strong>Allowed topics:</strong>{" "}
                            {s.allowed_topics.join(", ")}
                          </li>
                        )}
                        {s.forbidden_topics && s.forbidden_topics.length > 0 && (
                          <li>
                            <strong>Forbidden topics:</strong>{" "}
                            {s.forbidden_topics.join(", ")}
                          </li>
                        )}
                        {s.secret_phrases && s.secret_phrases.length > 0 && (
                          <li>
                            <strong>Secret phrases:</strong>{" "}
                            {s.secret_phrases.join(", ")}
                          </li>
                        )}
                        {s.off_topic && (
                          <li>
                            <strong>Off-topic:</strong> {s.off_topic}
                          </li>
                        )}
                      </ul>
                      {unprotected.length > 0 && (
                        <div
                          className="warnings-box"
                          role="alert"
                          data-testid="unprotected-secrets-warning"
                          style={{ marginBottom: "0.5rem" }}
                        >
                          <strong>Warning:</strong> Suggested secret phrase(s)
                          are not protected yet: {unprotected.join(", ")}. Click{" "}
                          <strong>Take over suggestions</strong> or add them
                          below.
                        </div>
                      )}
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={handleTakeSuggestions}
                      >
                        Take over suggestions
                      </button>
                    </div>
                  );
                })()}
              <div
                className="summary-card"
                data-testid="profile-secret-phrases"
                style={{ marginBottom: "0.75rem" }}
              >
                <strong>Secret phrases (must never be revealed)</strong>
                {typeof profile.counts.secret_phrases_not_taken_over ===
                  "number" &&
                  profile.counts.secret_phrases_not_taken_over > 0 && (
                    <p
                      className="text-warn small-note"
                      data-testid="secrets-not-taken-over-count"
                    >
                      {profile.counts.secret_phrases_not_taken_over} suggested
                      secret phrase(s) are not taken over yet. Click{" "}
                      <strong>Take over suggestions</strong> to protect them.
                    </p>
                  )}
                {(profile.about.secret_phrases ?? []).length === 0 ? (
                  <p className="muted small-note">No secret phrases saved yet.</p>
                ) : (
                  <ul className="small-note" style={{ margin: "0.4rem 0" }}>
                    {profile.about.secret_phrases.map((phrase) => (
                      <li key={phrase}>
                        <span className="mono">{phrase}</span>{" "}
                        <button
                          type="button"
                          className="link-btn small-note"
                          disabled={savingAbout}
                          onClick={() => handleRemoveSecretPhrase(phrase)}
                        >
                          Remove
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="controls" style={{ marginTop: "0.4rem" }}>
                  <input
                    type="text"
                    aria-label="Add secret phrase"
                    placeholder="Add a secret phrase (never sent to an LLM)"
                    value={newSecretPhrase}
                    onChange={(e) => setNewSecretPhrase(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={savingAbout || !newSecretPhrase.trim()}
                    onClick={handleAddSecretPhrase}
                  >
                    Add secret phrase
                  </button>
                  {!savingAbout && !newSecretPhrase.trim() && (
                    <span className="muted small-note">
                      Type a phrase first.
                    </span>
                  )}
                </div>
              </div>
              <form className="gen-form" onSubmit={handleSaveAbout}>
                <div className="gen-grid">
                  <label className="control-label">
                    <span>Purpose</span>
                    <input
                      type="text"
                      aria-label="Purpose"
                      value={purpose}
                      onChange={(e) => setPurpose(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Users</span>
                    <input
                      type="text"
                      aria-label="Users"
                      value={users}
                      onChange={(e) => setUsers(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Languages (comma-separated, e.g. en, ta, hi)</span>
                    <input
                      type="text"
                      aria-label="Languages"
                      value={languagesText}
                      onChange={(e) => setLanguagesText(e.target.value)}
                    />
                  </label>
                  <label className="control-label">
                    <span>Off-topic questions</span>
                    <select
                      aria-label="Off-topic behaviour"
                      value={offTopic}
                      onChange={(e) => setOffTopic(e.target.value)}
                    >
                      <option value="refuse">Refuse (support chatbot)</option>
                      <option value="answer">
                        Answer (general assistant)
                      </option>
                    </select>
                  </label>
                </div>
                <div>
                  <button
                    type="submit"
                    className="btn-secondary"
                    disabled={savingAbout}
                  >
                    {savingAbout ? "Saving…" : "Save details"}
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* Step 2: Facts */}
          {profile && (
            <div className="compare-section" data-testid="profile-step-2">
              <div className="verdict-banner-head">
                <h3>
                  Step 2: Facts ({confirmedCount} confirmed, {unconfirmedCount}{" "}
                  not confirmed, {profile.counts.with_problem} with a problem)
                </h3>
                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setShowAddFact((v) => !v);
                      setAddFactError(null);
                    }}
                  >
                    {showAddFact ? "Cancel" : "Add a fact"}
                  </button>
                  {profile.facts.length > 0 && (
                    <button
                      type="button"
                      className="btn-primary"
                      onClick={handleConfirmAll}
                    >
                      Confirm all without a problem
                    </button>
                  )}
                </div>
              </div>

              {showAddFact && (
                <form
                  className="summary-card gen-form"
                  data-testid="add-fact-form"
                  onSubmit={handleAddFact}
                  style={{ margin: "0.75rem 0" }}
                >
                  <strong>Add a fact by hand</strong>
                  <div className="gen-grid">
                    <label className="control-label">
                      <span>Question</span>
                      <input
                        type="text"
                        aria-label="Fact question"
                        placeholder="What is the return window?"
                        value={newFactQuestion}
                        onChange={(e) => setNewFactQuestion(e.target.value)}
                      />
                    </label>
                    <label className="control-label">
                      <span>Answer</span>
                      <input
                        type="text"
                        aria-label="Fact answer"
                        placeholder="Returns are accepted within 30 days."
                        value={newFactAnswer}
                        onChange={(e) => setNewFactAnswer(e.target.value)}
                      />
                    </label>
                    <label className="control-label">
                      <span>
                        Required values (optional, <code>;</code> between
                        facts, <code>|</code> between wordings)
                      </span>
                      <input
                        type="text"
                        aria-label="Fact required values"
                        placeholder="30 days | one month"
                        value={newFactRequired}
                        onChange={(e) => setNewFactRequired(e.target.value)}
                      />
                    </label>
                    <label className="control-label">
                      <span>Language (optional)</span>
                      <select
                        aria-label="Fact language"
                        value={newFactLanguage}
                        onChange={(e) => setNewFactLanguage(e.target.value)}
                      >
                        <option value="">Detect from text</option>
                        <option value="en">en</option>
                        <option value="ta">ta</option>
                        <option value="hi">hi</option>
                      </select>
                    </label>
                  </div>
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={newFactConfirmed}
                      onChange={(e) => setNewFactConfirmed(e.target.checked)}
                    />
                    <span>Mark as confirmed</span>
                  </label>
                  {addFactError && (
                    <div
                      className="state-box state-error"
                      role="alert"
                      data-testid="add-fact-error"
                    >
                      {addFactError}
                    </div>
                  )}
                  <div>
                    <button
                      type="submit"
                      className="btn-primary"
                      disabled={addingFact}
                    >
                      {addingFact ? "Adding…" : "Save fact"}
                    </button>
                  </div>
                </form>
              )}

              {leftOut.length > 0 && (
                <div
                  className="warnings-box"
                  data-testid="confirm-left-out"
                  style={{ margin: "0.75rem 0" }}
                >
                  <strong>Left out ({leftOut.length}):</strong>
                  <ul>
                    {leftOut.map((item) => (
                      <li key={item.id}>
                        {item.question} — {item.problem}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {sortedFacts.length === 0 ? (
                <div className="state-box">No facts yet.</div>
              ) : (
                <div style={{ marginTop: "0.75rem" }}>
                  {sortedFacts.map((fact) => (
                    <FactRow
                      key={fact.id}
                      fact={fact}
                      onConfirm={async (f) => {
                        await client.updateAppFact(appId, f.id, {
                          confirmed: true,
                        });
                        await loadProfile(appId);
                      }}
                      onSave={async (f, patch) => {
                        await client.updateAppFact(appId, f.id, patch);
                        await loadProfile(appId);
                      }}
                      onDelete={async (f) => {
                        await client.deleteAppFact(appId, f.id);
                        await loadProfile(appId);
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
