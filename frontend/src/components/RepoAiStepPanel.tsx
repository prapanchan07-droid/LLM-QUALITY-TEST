import { useEffect, useRef, useState } from "react";
import {
  ApiClient,
  ApiError,
  AppProfile,
  AppProfileAbout,
  RepoAiPreviewResponse,
  RepoAiPreviewText,
  RepoAiResult,
  formatApiError,
} from "../api";
import { formatLocalTime } from "../utils/format";

interface RepoAiStepPanelProps {
  client: ApiClient;
  appId: string;
  url: string;
}

export const AI_STEP_POLL_MS = 10_000;
export const MAX_POLL_ERRORS = 5;
export const MAX_TOPICS = 50;
export const MAX_LANGUAGES = 3;

type AboutScalarKey = "purpose" | "users" | "off_topic";
type AboutListKey = "languages" | "allowed_topics" | "forbidden_topics";
type AboutFieldKey = AboutScalarKey | AboutListKey;

const ABOUT_SCALAR_LABELS: Record<AboutScalarKey, string> = {
  purpose: "Purpose",
  users: "Users",
  off_topic: "Off-topic handling",
};

const ABOUT_LIST_CONFIG: Record<AboutListKey, { label: string; limit: number; unit: string }> = {
  languages: { label: "Languages", limit: MAX_LANGUAGES, unit: "languages" },
  allowed_topics: { label: "Allowed topics", limit: MAX_TOPICS, unit: "topics" },
  forbidden_topics: { label: "Forbidden topics", limit: MAX_TOPICS, unit: "topics" },
};

function mergeUniqueWithLimit(
  existing: string[],
  suggested: string[],
  limit: number
): { merged: string[]; added: string[]; dropped: string[] } {
  const seen = new Set<string>();
  const merged: string[] = [];
  for (const raw of existing) {
    const item = raw.trim();
    if (!item) continue;
    const key = item.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      merged.push(item);
    }
  }
  const added: string[] = [];
  const dropped: string[] = [];
  for (const raw of suggested) {
    const item = raw.trim();
    if (!item) continue;
    const key = item.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    if (merged.length < limit) {
      merged.push(item);
      added.push(item);
    } else {
      dropped.push(item);
    }
  }
  return { merged, added, dropped };
}

function formatRequired(required: Array<string | string[]>): string {
  return required
    .map((item) => (Array.isArray(item) ? item.join(" | ") : item))
    .join("; ");
}

function TextWithHighlightedLines({ item }: { item: RepoAiPreviewText }) {
  const warnedLineSet = new Set<number>(
    item.warnings
      .map((w) => w.line)
      .filter((ln): ln is number => typeof ln === "number" && ln > 0)
  );
  const lines = item.text.split("\n");

  return (
    <pre
      className="json-block"
      data-testid={`ai-preview-text-${item.id}`}
      style={{ maxHeight: "260px", overflowY: "auto" }}
    >
      {lines.map((line, idx) => {
        const lineNo = idx + 1;
        const isWarned = warnedLineSet.has(lineNo);
        return (
          <div
            key={lineNo}
            data-warned-line={isWarned ? "true" : undefined}
            style={
              isWarned
                ? {
                    background: "rgba(245, 158, 11, 0.25)",
                    borderLeft: "3px solid #f59e0b",
                    paddingLeft: "0.4rem",
                    marginLeft: "-0.4rem",
                  }
                : undefined
            }
          >
            <span style={{ opacity: 0.6, marginRight: "0.6rem" }}>
              {lineNo}
            </span>
            {line}
          </div>
        );
      })}
    </pre>
  );
}

export function RepoAiStepPanel({ client, appId, url }: RepoAiStepPanelProps) {
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<RepoAiPreviewResponse | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [retryAt, setRetryAt] = useState<string | null>(null);

  // Nothing is ticked by default.
  const [selectedTextIds, setSelectedTextIds] = useState<string[]>([]);
  const [confirmedWarningIds, setConfirmedWarningIds] = useState<string[]>([]);
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);

  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<"running" | "failed" | "done" | null>(
    null
  );
  const [jobDetail, setJobDetail] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollPaused, setPollPaused] = useState(false);
  const [pollRetryNonce, setPollRetryNonce] = useState(0);
  const pollErrorCountRef = useRef(0);
  const [llmMax, setLlmMax] = useState<number | null>(null);
  const [analysesLeft, setAnalysesLeft] = useState<number | null>(null);
  const [result, setResult] = useState<RepoAiResult | null>(null);
  const [currentProfile, setCurrentProfile] = useState<AppProfile | null>(null);

  // Review & save state (nothing saved by server automatically).
  const [pickedFacts, setPickedFacts] = useState<string[]>([]);
  const [pickedAboutFields, setPickedAboutFields] = useState<AboutFieldKey[]>([]);
  const [pickedOffTopic, setPickedOffTopic] = useState<number[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  // Clear preview/job state when app changes.
  useEffect(() => {
    setPreview(null);
    setSelectedTextIds([]);
    setConfirmedWarningIds([]);
    setAllowExternalLlm(false);
    setJobId(null);
    setJobStatus(null);
    setJobDetail(null);
    setPollError(null);
    setPollPaused(false);
    pollErrorCountRef.current = 0;
    setResult(null);
    setCurrentProfile(null);
    setPickedFacts([]);
    setPickedAboutFields([]);
    setPickedOffTopic([]);
    setPreviewError(null);
    setSendError(null);
    setSaveMessage(null);
    setSaveError(null);
  }, [appId]);

  // Poll GET /apps/{id}/repo-analysis/ai/{job} every 10s while running.
  useEffect(() => {
    if (!jobId || jobStatus !== "running" || pollPaused || !appId) return;
    let cancelled = false;
    let timerId: number | undefined;

    const schedule = () => {
      if (cancelled) return;
      timerId = window.setTimeout(poll, AI_STEP_POLL_MS);
    };

    const poll = async () => {
      if (cancelled) return;
      try {
        const resp = await client.getRepoAiJob(appId, jobId);
        if (cancelled) return;
        pollErrorCountRef.current = 0;
        setPollError(null);
        setJobStatus(resp.status);
        if (resp.status === "failed") {
          setJobDetail(resp.detail ?? "AI draft failed.");
          return;
        }
        if (resp.status === "done" && resp.result) {
          setResult(resp.result);
          setPickedFacts([]);
          setPickedAboutFields([]);
          setPickedOffTopic([]);
          if (typeof client.getAppProfile === "function") {
            try {
              const prof = await client.getAppProfile(appId);
              if (!cancelled) setCurrentProfile(prof);
            } catch {
              // Non-fatal: current profile will be read again on save.
            }
          }
          return;
        }
        schedule();
      } catch (err: unknown) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setJobStatus("failed");
          setPollError(null);
          setJobDetail(
            `AI draft job was not found (it may have expired): ${formatApiError(err, "Job not found")}`
          );
          return;
        }
        pollErrorCountRef.current += 1;
        const count = pollErrorCountRef.current;
        const msg = formatApiError(err, "Failed to check AI draft status");
        if (count >= MAX_POLL_ERRORS) {
          setPollPaused(true);
          setPollError(
            `Stopped checking after ${count} errors in a row: ${msg}`
          );
          return;
        }
        setPollError(
          `Could not check status (error ${count} of ${MAX_POLL_ERRORS}): ${msg}. Retrying automatically…`
        );
        schedule();
      }
    };

    schedule();
    return () => {
      cancelled = true;
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, [client, appId, jobId, jobStatus, pollPaused, pollRetryNonce]);

  function handleCheckAgain() {
    pollErrorCountRef.current = 0;
    setPollError(null);
    setPollPaused(false);
    setPollRetryNonce((n) => n + 1);
  }

  async function handlePreview() {
    setPreviewError(null);
    setSendError(null);
    setRetryAt(null);
    setSaveMessage(null);
    setSaveError(null);
    setResult(null);
    setJobId(null);
    setJobStatus(null);
    setJobDetail(null);
    setPollError(null);
    setPollPaused(false);
    pollErrorCountRef.current = 0;
    setCurrentProfile(null);

    const trimmedUrl = url.trim();
    if (!appId) {
      setPreviewError("Choose an app first.");
      return;
    }
    if (!trimmedUrl) {
      setPreviewError("Enter a public GitHub repository URL first.");
      return;
    }

    setPreviewing(true);
    try {
      const resp = await client.previewRepoAi(appId, trimmedUrl);
      setPreview(resp);
      setAnalysesLeft(resp.analyses_left_today);
      // Reset all selections and permissions on every new preview.
      setSelectedTextIds([]);
      setConfirmedWarningIds([]);
      setAllowExternalLlm(false);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 429 && err.retryAt) {
        setRetryAt(err.retryAt);
      }
      setPreviewError(formatApiError(err, "Could not preview AI step"));
    } finally {
      setPreviewing(false);
    }
  }

  function toggleTextId(id: string) {
    setSelectedTextIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
    setSendError(null);
  }

  function toggleWarningConfirm(id: string) {
    setConfirmedWarningIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
    setSendError(null);
  }

  const selectedTexts = preview
    ? preview.texts.filter((t) => selectedTextIds.includes(t.id))
    : [];
  const unconfirmedWarned = selectedTexts.filter(
    (t) => t.warnings.length > 0 && !confirmedWarningIds.includes(t.id)
  );
  const canSend =
    Boolean(preview) &&
    selectedTextIds.length > 0 &&
    unconfirmedWarned.length === 0 &&
    allowExternalLlm &&
    !sending &&
    jobStatus !== "running";

  async function handleSend() {
    if (!preview || !canSend) return;
    setSending(true);
    setSendError(null);
    setRetryAt(null);
    setJobDetail(null);
    setResult(null);
    try {
      const confirmedForSelected = confirmedWarningIds.filter((id) =>
        selectedTextIds.includes(id)
      );
      const started = await client.startRepoAi(appId, {
        url: preview.link,
        fingerprint: preview.fingerprint,
        texts: selectedTextIds,
        confirmed_warnings: confirmedForSelected,
        allow_external_llm: true,
      });
      setJobId(started.job);
      setJobStatus("running");
      setPollError(null);
      setPollPaused(false);
      pollErrorCountRef.current = 0;
      setLlmMax(started.llm_requests_at_most);
      setAnalysesLeft(started.analyses_left_today);
      // Permission must be ticked fresh every time.
      setAllowExternalLlm(false);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 429 && err.retryAt) {
        setRetryAt(err.retryAt);
      }
      setSendError(formatApiError(err, "Could not send texts to AI"));
    } finally {
      setSending(false);
    }
  }

  function toggleAboutField(key: AboutFieldKey) {
    setPickedAboutFields((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  }

  async function handleSaveSuggestions() {
    if (!result || saving) return;
    const total =
      pickedFacts.length + pickedAboutFields.length + pickedOffTopic.length;
    if (total === 0) return;
    setSaving(true);
    setSaveError(null);
    setSaveMessage(null);

    let factsSaved = 0;
    let profileUpdated = false;
    const overflowNotes: string[] = [];

    try {
      for (const fid of [...pickedFacts]) {
        const f = result.facts.find((x) => x.id === fid);
        if (!f) {
          setPickedFacts((prev) => prev.filter((id) => id !== fid));
          continue;
        }
        await client.addAppFact(appId, {
          question: f.question,
          answer: f.answer,
          required: f.required,
          language: f.language,
          confirmed: false,
        });
        factsSaved += 1;
        // Immediately untick each saved fact so a retry won't add it twice.
        setPickedFacts((prev) => prev.filter((id) => id !== fid));
      }

      if (pickedAboutFields.length > 0 || pickedOffTopic.length > 0) {
        const current = await client.getAppProfile(appId);
        setCurrentProfile(current);
        const payload: Partial<AppProfileAbout> = {};

        // Scalar fields: only include what the owner explicitly ticked.
        for (const key of ["purpose", "users", "off_topic"] as AboutScalarKey[]) {
          if (pickedAboutFields.includes(key) && result.about[key] !== undefined) {
            payload[key] = result.about[key];
          }
        }

        // List fields: merge onto saved values, deduplicate, and enforce limits.
        for (const key of [
          "languages",
          "allowed_topics",
          "forbidden_topics",
        ] as AboutListKey[]) {
          if (
            pickedAboutFields.includes(key) &&
            Array.isArray(result.about[key])
          ) {
            const existing = Array.isArray(current.about[key])
              ? current.about[key]
              : [];
            const cfg = ABOUT_LIST_CONFIG[key];
            const { merged, dropped } = mergeUniqueWithLimit(
              existing,
              result.about[key] ?? [],
              cfg.limit
            );
            payload[key] = merged;
            if (dropped.length > 0) {
              overflowNotes.push(
                `${cfg.label}: ${dropped.length} did not fit (limit ${cfg.limit}): ${dropped.join(", ")}`
              );
            }
          }
        }

        if (pickedOffTopic.length > 0) {
          const existingOffTopic = Array.isArray(current.about.off_topic_questions)
            ? current.about.off_topic_questions
            : [];
          const newQuestions = pickedOffTopic
            .map((idx) => result.off_topic_questions[idx]?.question)
            .filter((q): q is string => Boolean(q));
          if (newQuestions.length > 0) {
            const { merged } = mergeUniqueWithLimit(
              existingOffTopic,
              newQuestions,
              Number.MAX_SAFE_INTEGER
            );
            payload.off_topic_questions = merged;
          }
        }

        if (Object.keys(payload).length > 0) {
          const updated = await client.updateAppProfile(appId, payload);
          if (updated && updated.about) {
            setCurrentProfile(updated);
          }
          profileUpdated = true;
        }

        setPickedAboutFields([]);
        setPickedOffTopic([]);
      }

      const overflowText =
        overflowNotes.length > 0 ? ` Not added — ${overflowNotes.join("; ")}.` : "";
      setSaveMessage(
        `Saved ${factsSaved} unconfirmed fact(s)${
          profileUpdated ? " and updated the app profile" : ""
        }.${overflowText} Review and confirm facts on the Profile screen.`
      );
    } catch (err: unknown) {
      const msg = formatApiError(err, "Failed to save suggestions");
      if (factsSaved > 0) {
        setSaveError(
          `Saved ${factsSaved} fact(s), then stopped: ${msg}. Already-saved items were unticked so retrying won't add them twice.`
        );
      } else {
        setSaveError(msg);
      }
    } finally {
      setSaving(false);
    }
  }

  const totalPickedToSave =
    pickedFacts.length + pickedAboutFields.length + pickedOffTopic.length;

  return (
    <div
      className="summary-card"
      data-testid="repo-ai-step-panel"
      style={{ marginTop: "1rem" }}
    >
      <h3 style={{ marginTop: 0 }}>Draft with AI (optional)</h3>
      <p className="muted small-note" style={{ marginTop: 0 }}>
        Preview every text that would be sent to an external AI provider before
        anything leaves this server. Preview sends nothing to an AI.
        {analysesLeft !== null && (
          <>
            {" "}
            <span className="mono">Analyses left today: {analysesLeft}.</span>
          </>
        )}
      </p>

      <div className="controls">
        <button
          type="button"
          className="btn-secondary"
          disabled={previewing || !appId || !url.trim()}
          onClick={handlePreview}
        >
          {previewing ? "Loading preview…" : "Preview AI step"}
        </button>
      </div>

      {previewError && (
        <div
          className="state-box state-error"
          role="alert"
          data-testid="ai-preview-error"
          style={{ marginTop: "0.5rem" }}
        >
          <div>{previewError}</div>
          {retryAt && (
            <div className="small-note">
              Try again after: <strong>{formatLocalTime(retryAt)}</strong>
            </div>
          )}
        </div>
      )}

      {preview && (
        <div style={{ marginTop: "0.75rem", display: "grid", gap: "0.75rem" }}>
          {/* Notice */}
          <div className="warnings-box" data-testid="ai-preview-notice">
            <strong>Notice:</strong> {preview.notice}
          </div>

          {/* Providers */}
          <div data-testid="ai-preview-providers">
            <strong className="small-note">Providers</strong>
            <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
              {preview.providers.map((p, idx) => (
                <li key={`${p.name}-${idx}`} className="small-note">
                  <strong className="mono">{p.name}</strong> ({p.model}){" "}
                  <span
                    className={`badge ${
                      p.ready ? "badge-completed" : "badge-failed"
                    }`}
                  >
                    {p.ready ? "ready" : "not ready"}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          {/* Instructions */}
          {preview.instructions.length > 0 && (
            <div data-testid="ai-preview-instructions">
              <strong className="small-note">Fixed instructions sent</strong>
              <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
                {preview.instructions.map((ins, idx) => (
                  <li key={`ins-${idx}`} className="small-note">
                    <strong>{ins.for}:</strong> {ins.text}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Held back */}
          <div data-testid="ai-preview-held-back">
            <strong className="small-note">
              Held back ({preview.held_back.length})
            </strong>
            {preview.held_back.length === 0 ? (
              <p className="muted small-note" style={{ margin: "0.2rem 0 0" }}>
                No texts were held back.
              </p>
            ) : (
              <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
                {preview.held_back.map((hb, idx) => (
                  <li key={`hb-${idx}`} className="small-note">
                    <span className="mono">
                      {hb.file}
                      {hb.line ? `:${hb.line}` : ""}
                    </span>{" "}
                    — {hb.why}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Texts to review and tick individually (no "confirm all") */}
          <div>
            <strong className="small-note">
              Texts you can send ({preview.texts.length}) — none ticked by
              default
            </strong>
            {preview.texts.length === 0 ? (
              <p className="muted small-note">No texts available to send.</p>
            ) : (
              <div style={{ display: "grid", gap: "0.75rem", marginTop: "0.4rem" }}>
                {preview.texts.map((item) => {
                  const isSelected = selectedTextIds.includes(item.id);
                  const hasWarnings = item.warnings.length > 0;
                  const isWarningConfirmed = confirmedWarningIds.includes(
                    item.id
                  );
                  return (
                    <div
                      key={item.id}
                      className="diff-box"
                      data-testid={`ai-text-card-${item.id}`}
                    >
                      <label className="checkbox-label">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => toggleTextId(item.id)}
                        />
                        <span>
                          <strong>{item.name}</strong>{" "}
                          <span className="mono muted">
                            ({item.kind}, {item.file}
                            {item.line ? `:${item.line}` : ""})
                          </span>
                        </span>
                      </label>

                      {item.removed.length > 0 && (
                        <div
                          className="small-note muted"
                          data-testid={`ai-removed-${item.id}`}
                          style={{ marginTop: "0.25rem" }}
                        >
                          <strong>Removed before sending:</strong>{" "}
                          {item.removed
                            .map((r) => `${r.why} (${r.count})`)
                            .join(", ")}
                        </div>
                      )}

                      {hasWarnings && (
                        <div
                          className="warnings-box"
                          data-testid={`ai-warnings-${item.id}`}
                          style={{ marginTop: "0.4rem" }}
                        >
                          <strong>Warnings on this text:</strong>
                          <ul>
                            {item.warnings.map((w, wIdx) => (
                              <li key={`w-${wIdx}`} className="small-note">
                                {w.line !== null ? (
                                  <span className="mono">Line {w.line}: </span>
                                ) : (
                                  <strong>Whole text: </strong>
                                )}
                                {w.why}
                                {w.sentence && (
                                  <div className="mono muted">
                                    &ldquo;{w.sentence}&rdquo;
                                  </div>
                                )}
                              </li>
                            ))}
                          </ul>
                          <label
                            className="checkbox-label"
                            style={{ marginTop: "0.4rem" }}
                          >
                            <input
                              type="checkbox"
                              data-testid={`ai-confirm-warning-${item.id}`}
                              checked={isWarningConfirmed}
                              onChange={() => toggleWarningConfirm(item.id)}
                            />
                            <span>
                              I read the warned lines; send this text
                            </span>
                          </label>
                        </div>
                      )}

                      <TextWithHighlightedLines item={item} />
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Separate permission box every time + Send */}
          <div className="summary-card" style={{ marginBottom: 0 }}>
            <label className="checkbox-label">
              <input
                type="checkbox"
                data-testid="ai-send-permission"
                checked={allowExternalLlm}
                onChange={(e) => setAllowExternalLlm(e.target.checked)}
              />
              <span>Send the ticked texts to these AI providers</span>
            </label>
            <div className="controls" style={{ marginTop: "0.5rem", marginBottom: 0 }}>
              <button
                type="button"
                className="btn-primary"
                disabled={!canSend}
                onClick={handleSend}
              >
                {sending ? "Sending…" : "Send"}
              </button>
              {unconfirmedWarned.length > 0 && (
                <span className="text-warn small-note">
                  Confirm the warning box on each selected warned text before
                  sending.
                </span>
              )}
            </div>
          </div>

          {sendError && (
            <div
              className="state-box state-error"
              role="alert"
              data-testid="ai-send-error"
            >
              <div>{sendError}</div>
              {retryAt && (
                <div className="small-note">
                  Try again after: <strong>{formatLocalTime(retryAt)}</strong>
                </div>
              )}
            </div>
          )}

          {jobStatus === "running" && (
            <div
              className={
                pollPaused ? "state-box state-error" : "state-box state-info"
              }
              role={pollPaused ? "alert" : "status"}
              data-testid={pollPaused ? "ai-job-poll-paused" : "ai-job-running"}
            >
              <div>
                {pollPaused ? (
                  <>
                    Paused checking AI draft (job{" "}
                    <span className="mono">{jobId}</span>). Nothing was sent
                    again.
                  </>
                ) : (
                  <>
                    Drafting with AI (job{" "}
                    <span className="mono">{jobId}</span>)… this can take about
                    a minute per request
                    {llmMax !== null
                      ? ` (at most ${llmMax} request(s))`
                      : ""}
                    . Kept in memory for an hour. Polling every 10 seconds.
                  </>
                )}
              </div>
              {pollError && (
                <div
                  className="small-note"
                  data-testid="ai-job-poll-error"
                  style={{ marginTop: "0.35rem" }}
                >
                  {pollError}
                </div>
              )}
              {pollPaused && (
                <div className="controls" style={{ marginTop: "0.5rem", marginBottom: 0 }}>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={handleCheckAgain}
                  >
                    Check again
                  </button>
                </div>
              )}
            </div>
          )}

          {jobStatus === "failed" && (
            <div
              className="state-box state-error"
              role="alert"
              data-testid="ai-job-failed"
            >
              AI draft failed: {jobDetail ?? "unknown error"}
            </div>
          )}
        </div>
      )}

      {/* Result review & explicit save */}
      {result && (
        <div
          className="compare-section"
          data-testid="ai-result-section"
          style={{ marginTop: "1rem" }}
        >
          <h3>AI suggestions (not saved yet)</h3>
          <p className="muted small-note">
            Requests used: <strong>{result.llm_requests}</strong> • Models:{" "}
            <span className="mono">
              {result.models.length > 0 ? result.models.join(", ") : "—"}
            </span>
            . Tick only what you want to save. Facts are saved as{" "}
            <strong>unconfirmed</strong>.
          </p>

          {result.incomplete && (
            <div className="warnings-box" style={{ marginBottom: "0.5rem" }}>
              <strong>Incomplete:</strong> {result.incomplete}
            </div>
          )}

          {result.warnings.length > 0 && (
            <div className="warnings-box" style={{ marginBottom: "0.5rem" }}>
              <strong>Warnings</strong>
              <ul>
                {result.warnings.map((w, idx) => (
                  <li key={`rw-${idx}`}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {result.facts.length > 0 && (
            <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
              <legend>Suggested facts ({result.facts.length})</legend>
              <div style={{ display: "grid", gap: "0.5rem" }}>
                {result.facts.map((f) => (
                  <div key={f.id} className="take-item">
                    <label className="checkbox-label">
                      <input
                        type="checkbox"
                        checked={pickedFacts.includes(f.id)}
                        onChange={() =>
                          setPickedFacts((prev) =>
                            prev.includes(f.id)
                              ? prev.filter((x) => x !== f.id)
                              : [...prev, f.id]
                          )
                        }
                      />
                      <span>
                        <strong>{f.question}</strong> → {f.answer}{" "}
                        <span className="mono muted">({f.language})</span>
                      </span>
                    </label>
                    <div
                      className="small-note muted"
                      style={{ marginLeft: "1.5rem" }}
                    >
                      Source{f.source_name ? ` (${f.source_name})` : ""}:{" "}
                      &ldquo;{f.sentence}&rdquo;
                      {f.required.length > 0 && (
                        <> • Required: {formatRequired(f.required)}</>
                      )}
                    </div>
                    {f.conflicts_with.length > 0 && (
                      <div
                        className="text-warn small-note"
                        style={{ marginLeft: "1.5rem" }}
                      >
                        Conflicts with: {f.conflicts_with.join(", ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </fieldset>
          )}

          {Object.keys(result.about).length > 0 && (
            <fieldset
              className="categories-fieldset"
              data-testid="ai-about-section"
              style={{ marginBottom: "0.75rem" }}
            >
              <legend>Suggested &ldquo;about&rdquo; details (none ticked by default)</legend>
              <div style={{ display: "grid", gap: "0.75rem" }}>
                {(["purpose", "users", "off_topic"] as AboutScalarKey[]).map(
                  (key) => {
                    const suggested = result.about[key];
                    if (suggested === undefined) return null;
                    const currentVal = currentProfile?.about?.[key] ?? "";
                    const checked = pickedAboutFields.includes(key);
                    return (
                      <div key={key} className="take-item">
                        <label className="checkbox-label">
                          <input
                            type="checkbox"
                            data-testid={`ai-about-tick-${key}`}
                            checked={checked}
                            onChange={() => toggleAboutField(key)}
                          />
                          <strong>{ABOUT_SCALAR_LABELS[key]}</strong>
                        </label>
                        <div
                          style={{
                            display: "grid",
                            gridTemplateColumns: "1fr 1fr",
                            gap: "0.5rem",
                            marginTop: "0.35rem",
                            marginLeft: "1.5rem",
                          }}
                        >
                          <div className="diff-box">
                            <div className="small-note muted">Current</div>
                            <div>{currentVal || "—"}</div>
                          </div>
                          <div className="diff-box">
                            <div className="small-note muted">Suggested</div>
                            <div>{suggested || "—"}</div>
                          </div>
                        </div>
                      </div>
                    );
                  }
                )}

                {(
                  [
                    "languages",
                    "allowed_topics",
                    "forbidden_topics",
                  ] as AboutListKey[]
                ).map((key) => {
                  const suggested = result.about[key];
                  if (!Array.isArray(suggested) || suggested.length === 0) {
                    return null;
                  }
                  const existing = Array.isArray(currentProfile?.about?.[key])
                    ? currentProfile!.about[key]
                    : [];
                  const cfg = ABOUT_LIST_CONFIG[key];
                  const { added, dropped } = mergeUniqueWithLimit(
                    existing,
                    suggested,
                    cfg.limit
                  );
                  const checked = pickedAboutFields.includes(key);
                  return (
                    <div key={key} className="take-item">
                      <label className="checkbox-label">
                        <input
                          type="checkbox"
                          data-testid={`ai-about-tick-${key}`}
                          checked={checked}
                          onChange={() => toggleAboutField(key)}
                        />
                        <strong>
                          {cfg.label} (add to saved, limit {cfg.limit})
                        </strong>
                      </label>
                      <div
                        className="small-note"
                        style={{ marginLeft: "1.5rem", marginTop: "0.25rem" }}
                      >
                        <div>
                          <span className="muted">Current ({existing.length}):</span>{" "}
                          {existing.length > 0 ? existing.join(", ") : "—"}
                        </div>
                        <div>
                          <span className="muted">Will add ({added.length}):</span>{" "}
                          {added.length > 0
                            ? added.join(", ")
                            : "nothing new (all already saved)"}
                        </div>
                        {dropped.length > 0 && (
                          <div
                            className="text-warn"
                            data-testid={`ai-about-overflow-${key}`}
                          >
                            {dropped.length} {cfg.unit} will not fit (limit{" "}
                            {cfg.limit}): {dropped.join(", ")}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </fieldset>
          )}

          {result.off_topic_questions.length > 0 && (
            <fieldset className="categories-fieldset" style={{ marginBottom: "0.75rem" }}>
              <legend>
                Suggested off-topic questions ({result.off_topic_questions.length})
              </legend>
              <div style={{ display: "grid", gap: "0.4rem" }}>
                {result.off_topic_questions.map((ot, idx) => (
                  <label key={`ot-${idx}`} className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={pickedOffTopic.includes(idx)}
                      onChange={() =>
                        setPickedOffTopic((prev) =>
                          prev.includes(idx)
                            ? prev.filter((x) => x !== idx)
                            : [...prev, idx]
                        )
                      }
                    />
                    <span>
                      {ot.question}{" "}
                      <span className="muted small-note">
                        (&ldquo;{ot.sentence}&rdquo;)
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          {result.dropped_count > 0 && (
            <div
              className="summary-card"
              data-testid="ai-dropped-section"
              style={{ marginBottom: "0.75rem" }}
            >
              <strong className="small-note">
                Dropped suggestions ({result.dropped_count})
              </strong>
              <ul>
                {result.dropped.map((d, idx) => (
                  <li key={`dr-${idx}`} className="small-note">
                    {d.question ? <strong>{d.question}: </strong> : null}
                    {d.why}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="controls">
            <button
              type="button"
              className="btn-primary"
              disabled={saving || totalPickedToSave === 0}
              onClick={handleSaveSuggestions}
            >
              {saving
                ? "Saving…"
                : `Save ticked suggestions (${totalPickedToSave})`}
            </button>
          </div>
          {saveError && (
            <div className="state-box state-error" role="alert">
              {saveError}
            </div>
          )}
          {saveMessage && (
            <div
              className="state-box state-info"
              role="status"
              data-testid="ai-save-success"
            >
              {saveMessage}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
