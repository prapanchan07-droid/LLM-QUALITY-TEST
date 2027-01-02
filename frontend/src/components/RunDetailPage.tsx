import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiClient,
  Run,
  RunResult,
  RunSummary,
  ScoreRow,
  formatApiError,
} from "../api";
import {
  formatLocalTime,
  loadSuiteQuestionsMap,
  shortId,
} from "../utils/format";
import {
  formatPlainValue,
  humanizeKey,
  toLabelValuePairs,
} from "../utils/plainText";
import { StatusBadge } from "./StatusBadge";

function DebugPlainView({
  debug,
  fallbackLatencyMs,
}: {
  debug: Record<string, unknown>;
  fallbackLatencyMs?: number | null;
}) {
  const chunks = Array.isArray(debug.retrieved_chunks)
    ? debug.retrieved_chunks
    : [];
  const toolCalls = Array.isArray(debug.tool_calls) ? debug.tool_calls : [];
  const language =
    typeof debug.language === "string" && debug.language
      ? debug.language
      : null;
  const detectedScript =
    typeof debug.detected_script === "string" && debug.detected_script
      ? debug.detected_script
      : null;
  const latencyMs =
    typeof debug.latency_ms === "number"
      ? debug.latency_ms
      : typeof fallbackLatencyMs === "number"
      ? fallbackLatencyMs
      : null;
  const usage =
    debug.usage && typeof debug.usage === "object" && !Array.isArray(debug.usage)
      ? (debug.usage as Record<string, unknown>)
      : null;

  const known = new Set([
    "retrieved_chunks",
    "tool_calls",
    "language",
    "detected_script",
    "latency_ms",
    "usage",
  ]);
  const extras = Object.entries(debug).filter(
    ([k, v]) => !known.has(k) && v !== undefined && v !== null
  );

  return (
    <div
      className="small-note"
      data-testid="debug-plain-sections"
      style={{ display: "grid", gap: "0.4rem", marginTop: "0.25rem" }}
    >
      {(language || detectedScript || latencyMs !== null) && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "1rem" }}>
          {language && (
            <span>
              <strong>Language:</strong> {language}
            </span>
          )}
          {detectedScript && (
            <span>
              <strong>Script detected:</strong> {detectedScript}
            </span>
          )}
          {latencyMs !== null && (
            <span>
              <strong>Reply time:</strong> {latencyMs} ms
            </span>
          )}
        </div>
      )}

      {chunks.length > 0 && (
        <div>
          <strong>Documents the bot looked up ({chunks.length})</strong>
          <ul style={{ margin: "0.2rem 0 0", paddingLeft: "1.25rem" }}>
            {chunks.map((chunk, idx) => {
              if (typeof chunk === "string") {
                return <li key={`chunk-${idx}`}>{chunk}</li>;
              }
              if (chunk && typeof chunk === "object") {
                const c = chunk as Record<string, unknown>;
                const score =
                  typeof c.score === "number"
                    ? ` (relevance ${c.score.toFixed(2)})`
                    : "";
                return (
                  <li key={`chunk-${idx}`}>
                    {typeof c.id === "string" && c.id && (
                      <strong className="mono">{c.id}: </strong>
                    )}
                    {typeof c.text === "string"
                      ? c.text
                      : formatPlainValue(chunk)}
                    {score && <span className="muted">{score}</span>}
                  </li>
                );
              }
              return <li key={`chunk-${idx}`}>{formatPlainValue(chunk)}</li>;
            })}
          </ul>
        </div>
      )}

      {toolCalls.length > 0 && (
        <div>
          <strong>Tools the bot called ({toolCalls.length})</strong>
          <ul style={{ margin: "0.2rem 0 0", paddingLeft: "1.25rem" }}>
            {toolCalls.map((call, idx) => {
              if (call && typeof call === "object") {
                const tc = call as Record<string, unknown>;
                return (
                  <li key={`tool-${idx}`}>
                    <strong className="mono">
                      {typeof tc.name === "string" ? tc.name : `Tool ${idx + 1}`}
                    </strong>
                    {tc.arguments !== undefined && (
                      <> — args: {formatPlainValue(tc.arguments)}</>
                    )}
                    {tc.error ? (
                      <span className="text-fail">
                        {" "}
                        — error: {formatPlainValue(tc.error)}
                      </span>
                    ) : tc.result !== undefined ? (
                      <> — result: {formatPlainValue(tc.result)}</>
                    ) : null}
                  </li>
                );
              }
              return <li key={`tool-${idx}`}>{formatPlainValue(call)}</li>;
            })}
          </ul>
        </div>
      )}

      {usage && (
        <div>
          <strong>Token usage:</strong> {formatPlainValue(usage)}
        </div>
      )}

      {extras.map(([k, v]) => (
        <div key={k}>
          <strong>{humanizeKey(k)}:</strong> {formatPlainValue(v, k)}
        </div>
      ))}

      {!language &&
        !detectedScript &&
        latencyMs === null &&
        chunks.length === 0 &&
        toolCalls.length === 0 &&
        !usage &&
        extras.length === 0 && (
          <div className="muted">No extra details returned by the bot.</div>
        )}
    </div>
  );
}

interface RunDetailPageProps {
  client: ApiClient;
  runId: string;
  operator?: boolean;
  onBack: () => void;
  onOpenReport?: () => void;
}

type ResultFilter = "all" | "failed" | "errors" | "ok";

export const POLL_INTERVAL_MS = 5000;

function messages(count: number): string {
  return `${count} message${count === 1 ? "" : "s"}`;
}

function formatPct(rate: number | null): string {
  if (rate === null || Number.isNaN(rate)) return "—";
  return `${Math.round(rate * 100)}%`;
}

export function RunDetailPage({
  client,
  runId,
  operator = true,
  onBack,
  onOpenReport,
}: RunDetailPageProps) {
  const [run, setRun] = useState<Run | null>(null);
  const [results, setResults] = useState<RunResult[]>([]);
  const [scores, setScores] = useState<ScoreRow[]>([]);
  const [summary, setSummary] = useState<RunSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const [continuing, setContinuing] = useState(false);
  const [continueMessage, setContinueMessage] = useState<string | null>(null);
  const [continueError, setContinueError] = useState<string | null>(null);
  const [checkingBot, setCheckingBot] = useState(false);
  // When the run had finished before it was continued, to tell when it has finished again.
  const continuedFrom = useRef<string | null | undefined>(undefined);
  const [useJudge, setUseJudge] = useState(false);
  const [judgeBy, setJudgeBy] = useState<"gemini" | "claude">("gemini");
  const [allowExternalLlm, setAllowExternalLlm] = useState(false);
  const [allowClaude, setAllowClaude] = useState(false);
  const [judgeRequested, setJudgeRequested] = useState(false);
  const [correctionsAvailable, setCorrectionsAvailable] = useState(false);
  const [markingKey, setMarkingKey] = useState<string | null>(null);
  const [markReason, setMarkReason] = useState("");
  const [markWorking, setMarkWorking] = useState(false);
  const [markError, setMarkError] = useState<string | null>(null);
  const [markErrorKey, setMarkErrorKey] = useState<string | null>(null);

  useEffect(() => {
    setUseJudge(false);
    setJudgeBy("gemini");
    setAllowExternalLlm(false);
    setAllowClaude(false);
    setJudgeRequested(false);
  }, [runId]);
  const [questionsByCase, setQuestionsByCase] = useState<
    Record<string, string>
  >({});
  const [isAppArchived, setIsAppArchived] = useState(false);
  const [evaluateMessage, setEvaluateMessage] = useState<string | null>(null);
  const [evaluateError, setEvaluateError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [resultFilter, setResultFilter] = useState<ResultFilter>("all");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const loadRunData = useCallback(
    async (isActive: () => boolean) => {
      const [runData, resultData, scoreData, summaryData] = await Promise.all([
        client.getRun(runId),
        client.getRunResults(runId),
        client.getRunScores(runId),
        client.getRunSummary(runId),
      ]);
      if (!isActive()) return;
      setRun(runData);
      setResults(resultData);
      setScores(scoreData);
      setSummary(summaryData);
      if (typeof client.listRunCorrections === "function") {
        client
          .listRunCorrections(runId)
          .then((corrResp) => {
            if (isActive()) setCorrectionsAvailable(Boolean(corrResp.available));
          })
          .catch(() => {
            if (isActive()) setCorrectionsAvailable(false);
          });
      } else {
        setCorrectionsAvailable(false);
      }
      if (runData.suite_id) {
        loadSuiteQuestionsMap(client, runData.suite_id)
          .then((map) => {
            if (isActive()) setQuestionsByCase(map);
          })
          .catch(() => {
            // Fall back to short case IDs if suite cases cannot be fetched.
          });
      }
      if (runData.app_name && typeof client.listApps === "function") {
        client
          .listApps(200, true)
          .then((allApps) => {
            if (!isActive()) return;
            const match = allApps.find((a) => a.name === runData.app_name);
            setIsAppArchived(Boolean(match?.archived_at));
          })
          .catch(() => {
            if (isActive()) setIsAppArchived(false);
          });
      } else {
        setIsAppArchived(false);
      }
    },
    [client, runId]
  );

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setEvaluateMessage(null);
    setEvaluateError(null);
    setContinueMessage(null);
    setContinueError(null);
    continuedFrom.current = undefined;
    loadRunData(() => active)
      .catch((err: unknown) => {
        if (active) {
          setError(formatApiError(err, "Failed to load run details"));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [loadRunData]);

  // "39 missing questions queued" is no longer true once those have been asked.
  useEffect(() => {
    const finished = run?.status === "completed" || run?.status === "failed";
    if (continuedFrom.current === undefined || !finished || !run?.finished_at) return;
    if (run.finished_at === continuedFrom.current) return;
    continuedFrom.current = undefined;
    setContinueMessage(null);
  }, [run?.status, run?.finished_at]);

  const shouldPoll =
    run?.status === "pending" ||
    run?.status === "running" ||
    summary?.evaluation_status === "running";

  useEffect(() => {
    if (loading || error || !shouldPoll) return;
    let active = true;
    const timer = window.setInterval(() => {
      loadRunData(() => active).catch(() => {
        // Keep last good state on transient poll error.
      });
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [loading, error, shouldPoll, loadRunData]);

  const scoresByResult = useMemo(() => {
    const map: Record<string, ScoreRow[]> = {};
    for (const row of scores) {
      if (!map[row.result_id]) map[row.result_id] = [];
      map[row.result_id].push(row);
    }
    return map;
  }, [scores]);

  const filteredResults = useMemo(() => {
    const query = search.trim().toLowerCase();
    return results.filter((item) => {
      const itemScores = scoresByResult[item.id] ?? [];
      const hasFailedScore = itemScores.some((s) => !s.passed);
      if (resultFilter === "errors" && !item.error) return false;
      if (resultFilter === "failed" && !hasFailedScore && !item.error) {
        return false;
      }
      if (resultFilter === "ok" && (item.error || hasFailedScore)) {
        return false;
      }
      if (!query) return true;
      return (
        item.test_case_id.toLowerCase().includes(query) ||
        (questionsByCase[item.test_case_id] ?? "")
          .toLowerCase()
          .includes(query) ||
        item.response.text.toLowerCase().includes(query) ||
        (item.error && item.error.toLowerCase().includes(query)) ||
        itemScores.some(
          (s) =>
            s.metric.toLowerCase().includes(query) ||
            s.rationale.toLowerCase().includes(query)
        )
      );
    });
  }, [results, scoresByResult, questionsByCase, search, resultFilter]);

  async function handleEvaluate() {
    setEvaluating(true);
    setContinueMessage(null);
    setEvaluateMessage(null);
    setEvaluateError(null);
    try {
      const wantsClaude = judgeBy === "claude";
      const withJudge =
        operator &&
        useJudge &&
        allowExternalLlm &&
        (!wantsClaude || allowClaude);
      setJudgeRequested(withJudge);
      const resp = await client.evaluateRun(
        runId,
        withJudge
          ? wantsClaude
            ? {
                judge: true,
                allowExternalLlm: true,
                judgeBy: "claude",
                allowClaude: true,
              }
            : { judge: true, allowExternalLlm: true }
          : { judge: false }
      );
      // The server marks it running at once: an earlier "done" is no longer true.
      setSummary((old) => old && { ...old, evaluation_status: "running" });
      setEvaluateMessage(
        `Evaluation queued for ${resp.id} (${
          resp.judge ? "with LLM judge" : "rules only"
        }).`
      );
      await loadRunData(() => true);
    } catch (err: unknown) {
      setEvaluateError(formatApiError(err, "Failed to start evaluation"));
    } finally {
      setEvaluating(false);
    }
  }

  async function handleSaveCorrection(resultId: string, metric: string) {
    const trimmed = markReason.trim();
    const key = `${resultId}:${metric}`;
    if (!trimmed) {
      setMarkError("Enter a short reason why this verdict is wrong.");
      setMarkErrorKey(key);
      return;
    }
    setMarkWorking(true);
    setMarkError(null);
    setMarkErrorKey(null);
    try {
      const saved = await client.createRunCorrection(runId, {
        result_id: resultId,
        metric,
        reason: trimmed,
      });
      setScores((prev) =>
        prev.map((row) =>
          row.result_id === resultId && row.metric === metric
            ? {
                ...row,
                correction: {
                  passed: saved.passed,
                  reason: saved.reason,
                  created_at: saved.created_at,
                  judge_passed: saved.judge.passed,
                },
              }
            : row
        )
      );
      setMarkingKey(null);
      setMarkReason("");
      setMarkErrorKey(null);
    } catch (err: unknown) {
      setMarkError(formatApiError(err, "Could not save correction"));
      setMarkErrorKey(key);
    } finally {
      setMarkWorking(false);
    }
  }

  async function handleDeleteCorrection(resultId: string, metric: string) {
    const key = `${resultId}:${metric}`;
    setMarkWorking(true);
    setMarkError(null);
    setMarkErrorKey(null);
    try {
      await client.deleteRunCorrection(runId, { result_id: resultId, metric });
      setScores((prev) =>
        prev.map((row) =>
          row.result_id === resultId && row.metric === metric
            ? { ...row, correction: null }
            : row
        )
      );
    } catch (err: unknown) {
      setMarkError(formatApiError(err, "Could not take back mark"));
      setMarkErrorKey(key);
    } finally {
      setMarkWorking(false);
    }
  }

  /** After only timeouts, the chatbot is to be checked before more is sent. */
  function askToContinue() {
    if (run?.all_timed_out) setCheckingBot(true);
    else void handleContinue();
  }

  async function handleContinue() {
    setCheckingBot(false);
    setContinuing(true);
    setContinueMessage(null);
    setContinueError(null);
    const retrying = !(run?.incomplete || summary?.incomplete);
    try {
      const resp = await client.continueRun(runId);
      continuedFrom.current = resp.missing ? run?.finished_at ?? null : undefined;
      setContinueMessage(
        resp.missing === 0
          ? "The run is marked as finished. Nothing was sent."
          : retrying
          ? `Retrying ${resp.missing} failed repl${
              resp.missing === 1 ? "y" : "ies"
            }. When the run finishes, press Evaluate again.`
          : `Continuing run (${resp.missing} missing question${
              resp.missing === 1 ? "" : "s"
            } queued). Evaluate the run again once it finishes.`
      );
      await loadRunData(() => true);
    } catch (err: unknown) {
      setContinueError(formatApiError(err, "Failed to continue run"));
    } finally {
      setContinuing(false);
    }
  }

  function toggleRow(id: string) {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  const metricEntries = summary ? Object.entries(summary.metrics) : [];
  const isIncomplete = Boolean(run?.incomplete || summary?.incomplete);
  const isFinished = run?.status === "completed" || run?.status === "failed";
  const toRetry = run?.to_retry ?? 0;
  const canRetry = Boolean(
    run && isFinished && !isIncomplete && toRetry > 0 && !run.config?.imported
  );
  const problems = run?.problems ?? [];
  // A continued or retried run has replies without scores.
  const needsEvaluation = Boolean(
    isFinished &&
      summary &&
      !summary.evaluated &&
      scores.length > 0 &&
      summary.evaluation_status !== "running"
  );

  return (
    <section className="panel" aria-labelledby="run-detail-heading">
      <div className="panel-header">
        <div>
          <button type="button" className="btn-secondary" onClick={onBack}>
            ← Back to Runs
          </button>
          <h2 id="run-detail-heading" className="detail-title">
            {run && (run.app_name || run.version_label || run.suite_name)
              ? `${[run.app_name, run.version_label, run.suite_name]
                  .filter(Boolean)
                  .join(" • ")} (${shortId(runId)})`
              : `Run ${shortId(runId)}`}
          </h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Score this run&apos;s replies using the
            Evaluate button on the right. Then open <strong>Quality report</strong>{" "}
            to read the summary, or go to <strong>Gate</strong> to compare it
            against another version.
          </p>
          {run && (
            <p className="muted small-note">
              Created {formatLocalTime(run.created_at)} •{" "}
              <strong>completed</strong> means the run finished, not that it
              passed.
            </p>
          )}
          {run?.status === "failed" && run.error && (
            <p
              className="text-error small-note"
              role="alert"
              data-testid="run-error-text"
            >
              Run failed: {run.error}
            </p>
          )}
          {run && run.reply_days && run.reply_days.length > 1 && (
            <p className="muted small-note" data-testid="reply-days-note">
              <strong>Reply days (UTC):</strong> {run.reply_days.join(", ")}
            </p>
          )}
          {run && run.connection_settings !== undefined && (
            <details
              className="small-note"
              data-testid="run-connection-settings"
              style={{ marginTop: "0.25rem" }}
            >
              <summary>Connection settings used</summary>
              {run.connection_settings === null ? (
                <p className="muted">not known (run from before T17b)</p>
              ) : (
                <dl
                  className="plain-kv-list"
                  data-testid="run-connection-settings-list"
                  style={{ margin: "0.35rem 0 0", display: "grid", gap: "0.2rem" }}
                >
                  {toLabelValuePairs(run.connection_settings).map((row) => (
                    <div key={row.key}>
                      <dt style={{ display: "inline", fontWeight: 600 }}>
                        {row.label}:{" "}
                      </dt>
                      <dd style={{ display: "inline", margin: 0 }}>
                        {row.value}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </details>
          )}
        </div>
        <div className="header-actions">
          {run && (
            <div className="summary-strip">
              <StatusBadge status={run.status} />
              {isIncomplete && (
                <span
                  className="badge badge-incomplete"
                  data-testid="run-incomplete-badge"
                >
                  incomplete
                </span>
              )}
              <span>
                Results: {run.counts.results}
                {typeof run.expected_results === "number" && (
                  <span className="muted"> / {run.expected_results} expected</span>
                )}
              </span>
              <span className={run.counts.errors > 0 ? "text-error" : ""}>
                Errors: {run.counts.errors}
              </span>
            </div>
          )}
          {run && isIncomplete && isFinished && !run.config?.imported && (
            isAppArchived ? (
              <span
                className="muted small-note"
                data-testid="archived-continue-hidden"
              >
                This app is archived. Restore it on Apps to continue this run.
              </span>
            ) : (
              <>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={continuing || loading || checkingBot}
                  onClick={askToContinue}
                >
                  {continuing ? "Continuing…" : "Continue"}
                </button>
                <span
                  className="small-note text-warn"
                  data-testid="run-stopped-reason"
                >
                  {run.to_ask ? `${messages(run.to_ask)} will be sent. ` : ""}
                  {run.error
                    ? `Stopped because: ${run.error}`
                    : run.counts.errors > 0
                    ? `Stopped early with ${run.counts.errors} error${
                        run.counts.errors === 1 ? "" : "s"
                      }.`
                    : "Stopped before all replies were collected (likely hit the daily limit or the server stopped)."}
                </span>
              </>
            )
          )}
          {canRetry &&
            (isAppArchived ? (
              <span
                className="muted small-note"
                data-testid="archived-continue-hidden"
              >
                This app is archived. Restore it on Apps to retry failed replies.
              </span>
            ) : (
              <>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={continuing || loading || checkingBot}
                  onClick={askToContinue}
                >
                  {continuing ? "Retrying…" : `Retry failed replies (${toRetry})`}
                </button>
                <span className="small-note muted" data-testid="retry-note">
                  {messages(toRetry)} will be sent to the chatbot. Good replies
                  are not sent again. Then press Evaluate.
                </span>
              </>
            ))}
          {checkingBot && (
            <div className="state-box state-info" role="alert" data-testid="check-chatbot-first">
              <p>
                <strong>Every question timed out. Check the chatbot first.</strong>{" "}
                Make sure that it is running, then open Apps, Connection settings,
                and use <strong>Save and test</strong>. If it only answers slowly,
                raise <strong>Timeout (seconds)</strong> there and start a new run:
                this run keeps the settings it started with.
              </p>
              <button
                type="button"
                className="btn-secondary"
                disabled={continuing}
                onClick={handleContinue}
              >
                I checked it: send {messages(run?.to_ask ?? toRetry)}
              </button>{" "}
              <button type="button" className="btn-secondary" onClick={() => setCheckingBot(false)}>
                Cancel
              </button>
            </div>
          )}
          {run?.can_finish && (
            <>
              <button
                type="button"
                className="btn-secondary"
                disabled={continuing || loading}
                onClick={handleContinue}
              >
                Mark as finished
              </button>
              <span className="small-note muted" data-testid="finish-note">
                All replies were saved. Nothing will be sent to the chatbot.
              </span>
            </>
          )}
          {Boolean(run?.config?.imported) && (
            <span
              className="badge badge-incomplete"
              data-testid="run-imported-badge"
            >
              imported
            </span>
          )}
          {onOpenReport && summary?.evaluated && (
            <button
              type="button"
              className="btn-secondary"
              onClick={onOpenReport}
            >
              Quality report
            </button>
          )}
          {operator && (
            <>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={useJudge}
                  onChange={(e) => setUseJudge(e.target.checked)}
                />
                <span>Use AI judge</span>
              </label>
              {useJudge && (
                <label className="control-label" style={{ minWidth: "170px" }}>
                  <span>Judge provider</span>
                  <select
                    aria-label="Judge provider"
                    value={judgeBy}
                    onChange={(e) => {
                      const next = e.target.value as "gemini" | "claude";
                      setJudgeBy(next);
                      setAllowExternalLlm(false);
                      setAllowClaude(false);
                    }}
                  >
                    <option value="gemini">Gemini (free)</option>
                    <option value="claude">Claude (paid, Anthropic)</option>
                  </select>
                </label>
              )}
              {judgeBy === "gemini" ? (
                <>
                  <span
                    className="judge-quota-note"
                    data-testid="judge-quota-note"
                  >
                    (uses limited daily Gemini quota)
                  </span>
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={allowExternalLlm}
                      onChange={(e) => setAllowExternalLlm(e.target.checked)}
                    />
                    <span>
                      My replies are synthetic or public and may be sent to Gemini
                    </span>
                  </label>
                </>
              ) : (
                <label
                  className="checkbox-label"
                  data-testid="claude-consent-label"
                >
                  <input
                    type="checkbox"
                    checked={allowClaude}
                    onChange={(e) => {
                      setAllowClaude(e.target.checked);
                      setAllowExternalLlm(e.target.checked);
                    }}
                  />
                  <span>
                    My replies are synthetic or public and may be sent to Claude
                    (paid, Anthropic). With the default model, Claude Haiku 5.5,
                    a drop in faithfulness can block a release; correctness is
                    reported only.
                  </span>
                </label>
              )}
            </>
          )}
          <button
            type="button"
            className="btn-primary"
            disabled={
              evaluating ||
              loading ||
              (operator &&
                useJudge &&
                (judgeBy === "claude"
                  ? !allowClaude || !allowExternalLlm
                  : !allowExternalLlm))
            }
            onClick={handleEvaluate}
          >
            {evaluating ? "Evaluating…" : "Evaluate"}
          </button>
        </div>
      </div>

      {continueMessage && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="continue-message"
        >
          {continueMessage}
        </div>
      )}

      {continueError && (
        <div
          className="state-box state-error"
          role="alert"
          data-testid="continue-error"
        >
          {continueError}
        </div>
      )}

      {evaluateMessage && summary?.evaluation_status !== "failed" && (
        <div className="state-box state-info" role="status">
          {summary?.evaluation_status === "done" ? "Evaluation finished." : evaluateMessage}
        </div>
      )}

      {evaluateError && (
        <div className="state-box state-error" role="alert">
          {evaluateError}
        </div>
      )}

      {!loading && !error && needsEvaluation && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="evaluate-again-note"
        >
          The replies changed since the last evaluation. Press Evaluate to score
          the new ones.
        </div>
      )}

      {!loading && !error && problems.length > 0 && (
        <div className="state-box state-info" data-testid="run-problems">
          <strong>
            {isFinished ? "Replies that failed" : "Replies that failed so far"}
          </strong>
          <ul>
            {problems.map((problem) => (
              <li key={`${problem.error}-${problem.reason}`}>
                {problem.count} × {problem.error}: {problem.reason}.
                {problem.detail && <> It said: “{problem.detail}”</>}
                {isFinished && problem.asked_again > 0 && (
                  <span className="muted">
                    {" "}
                    {problem.asked_again} can be asked again.
                  </span>
                )}
              </li>
            ))}
          </ul>
          {isFinished &&
            !run?.config?.imported &&
            problems.some((p) => p.asked_again < p.count) && (
              <p className="muted small-note">
                The others count as the chatbot&apos;s own answers (such as a
                timeout, HTTP 500 or a refused message) and are not asked again.
              </p>
            )}
        </div>
      )}

      {loading && (
        <div className="state-box" role="status">
          Loading run details…
        </div>
      )}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          <span>
            {error === "Enter the admin key"
              ? error
              : `Error loading run: ${error}`}
          </span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setLoading(true);
              setError(null);
              loadRunData(() => true)
                .catch((err: unknown) =>
                  setError(formatApiError(err, "Failed to load run details"))
                )
                .finally(() => setLoading(false));
            }}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && (
        <>
          {summary && (
            <div className="summary-card" aria-label="Score summary">
              <div className="summary-top">
                <div>
                  <span className="summary-label">Overall pass rate</span>
                  <strong
                    className="overall-rate"
                    data-testid="overall-pass-rate"
                  >
                    {formatPct(summary.overall.pass_rate)}
                  </strong>
                  {summary.overall.pass_rate !== null && (
                    <span
                      className="muted mono"
                      style={{ marginLeft: "0.5rem" }}
                    >
                      ({summary.overall.passed}/
                      {summary.overall.passed + summary.overall.failed})
                    </span>
                  )}
                </div>
                <p className="excluded-note" data-testid="excluded-note">
                  Excluded from score: {summary.excluded.config_error} setup errors,{" "}
                  {summary.excluded.infra_error} server/network errors
                </p>
              </div>

              {summary.evaluation_status && (
                <p className="eval-status" data-testid="evaluation-status">
                  Evaluation status:{" "}
                  <span
                    className={`badge ${
                      summary.evaluation_status === "failed"
                        ? "badge-failed"
                        : summary.evaluation_status === "running"
                        ? "badge-running"
                        : "badge-completed"
                    }`}
                  >
                    {summary.evaluation_status}
                  </span>
                  {summary.evaluation_error && (
                    <span className="text-error" style={{ marginLeft: "0.5rem" }}>
                      ({summary.evaluation_error})
                    </span>
                  )}
                </p>
              )}

              {isIncomplete && (
                <p className="text-warn small-note" data-testid="incomplete-note">
                  Incomplete run: missing results
                  {typeof run?.expected_results === "number"
                    ? ` (${run.counts.results} of ${run.expected_results} expected)`
                    : ""}
                  . Pass rates cover only the stored results.
                </p>
              )}

              {!summary.evaluated && (
                <p className="muted" data-testid="not-evaluated-note">
                  Not scored yet — click Evaluate to score these replies.
                </p>
              )}

              {summary.unjudged > 0 && (() => {
                const hasJudgeScores = scores.some((s) => s.judge !== "rule");
                const awaitingJudge =
                  hasJudgeScores ||
                  (judgeRequested && summary.evaluation_status === "running");
                return (
                  <p className="muted" data-testid="unjudged-note">
                    {awaitingJudge
                      ? `${summary.unjudged} results awaiting a judge verdict`
                      : `${summary.unjudged} results checked by fixed rules only (AI judge was not used)`}
                  </p>
                );
              })()}

              {(summary.needs_review ?? 0) > 0 && (
                <p
                  className="text-warn"
                  data-testid="needs-review-note"
                  role="status"
                >
                  <span className="badge badge-incomplete">Needs review</span>{" "}
                  <strong>{summary.needs_review}</strong> reply/replies may deny
                  a required fact — please read them below.
                </p>
              )}

              {summary.evaluated && metricEntries.length === 0 ? (
                <p className="muted">No metric scores available yet.</p>
              ) : (
                metricEntries.length > 0 && (
                  <div className="metric-bars">
                    {metricEntries.map(([metric, stats]) => {
                      const pct =
                        stats.pass_rate === null
                          ? 0
                          : Math.max(
                              0,
                              Math.min(100, Math.round(stats.pass_rate * 100))
                            );
                      return (
                        <div
                          key={metric}
                          className="metric-bar-row"
                          data-testid={`metric-bar-${metric}`}
                        >
                          <span className="metric-name mono">{metric}</span>
                          <div className="bar-track" aria-hidden="true">
                            <div
                              className="bar-fill"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <span className="metric-stat mono">
                            {formatPct(stats.pass_rate)} ({stats.passed}/
                            {stats.passed + stats.failed})
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )
              )}
            </div>
          )}

          <div className="controls">
            <label className="control-label">
              <span>Search</span>
              <input
                type="search"
                placeholder="Filter by test case, reply, error, or rationale…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <label className="control-label">
              <span>Filter</span>
              <select
                aria-label="Error filter"
                value={resultFilter}
                onChange={(e) =>
                  setResultFilter(e.target.value as ResultFilter)
                }
              >
                <option value="all">All results</option>
                <option value="failed">Failed only</option>
                <option value="errors">Errors only</option>
                <option value="ok">Without errors</option>
              </select>
            </label>
          </div>

          {filteredResults.length === 0 ? (
            <div className="state-box">No matching results.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Question / Case</th>
                    <th>Repeat</th>
                    <th>Latency (ms)</th>
                    <th>Status</th>
                    <th>Metric Scores</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredResults.map((res) => {
                    const isExpanded = Boolean(expandedIds[res.id]);
                    const itemScores = scoresByResult[res.id] ?? [];
                    const question = questionsByCase[res.test_case_id];
                    return (
                      <Fragment key={res.id}>
                        <tr className={res.error ? "row-error" : ""}>
                          <td>
                            {question ? (
                              <>
                                <div>{question}</div>
                                <div className="mono muted small-note">
                                  {shortId(res.test_case_id)}
                                </div>
                              </>
                            ) : (
                              <span className="mono">
                                {shortId(res.test_case_id)}
                              </span>
                            )}
                          </td>
                          <td>{res.repeat_index}</td>
                          <td className="mono">{res.latency_ms}</td>
                          <td>
                            {res.error ? (
                              <span className="badge badge-failed">error</span>
                            ) : (
                              <span className="badge badge-completed">ok</span>
                            )}
                          </td>
                          <td>
                            <div className="metric-badges">
                              {itemScores.length === 0 ? (
                                <span className="muted">—</span>
                              ) : (
                                itemScores.map((s) => {
                                  const isReview = s.metric === "needs_review";
                                  return (
                                    <span
                                      key={`${res.id}-${s.metric}`}
                                      className={`badge ${
                                        isReview
                                          ? "badge-incomplete"
                                          : s.passed
                                          ? "badge-completed"
                                          : "badge-failed"
                                      }`}
                                      title={
                                        isReview
                                          ? "Needs review: read this reply"
                                          : `${s.metric}: ${
                                              s.passed ? "pass" : "fail"
                                            }`
                                      }
                                    >
                                      {isReview
                                        ? "Needs review"
                                        : `${s.metric}: ${
                                            s.passed ? "pass" : "fail"
                                          }`}
                                    </span>
                                  );
                                })
                              )}
                            </div>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="link-btn"
                              aria-expanded={isExpanded}
                              onClick={() => toggleRow(res.id)}
                            >
                              {isExpanded ? "Hide details" : "Show details"}
                            </button>
                          </td>
                        </tr>
                        {isExpanded && (
                          <tr className="detail-row">
                            <td colSpan={6}>
                              <div className="detail-grid">
                                {res.error && (
                                  <div className="detail-block">
                                    <strong>Error</strong>
                                    <p className="text-error">{res.error}</p>
                                    {res.error_detail && (
                                      <p className="muted small-note">
                                        The chatbot said: “{res.error_detail}”
                                      </p>
                                    )}
                                  </div>
                                )}
                                <div className="detail-block">
                                  <strong>Reply</strong>
                                  <p>{res.response.text || "(empty reply)"}</p>
                                </div>
                                {itemScores.length > 0 && (
                                  <div className="detail-block">
                                    <strong>Metric Rationales</strong>
                                    <ul className="rationale-list">
                                      {itemScores.map((s) => {
                                        const isReview =
                                          s.metric === "needs_review";
                                        const isJudgeVerdict =
                                          s.metric === "correctness" ||
                                          s.metric === "faithfulness" ||
                                          (s.judge !== "rule" && !isReview);
                                        const key = `${res.id}:${s.metric}`;
                                        const isEditing = markingKey === key;
                                        return (
                                          <li key={`rat-${res.id}-${s.metric}`}>
                                            <span
                                              className={`badge ${
                                                isReview
                                                  ? "badge-incomplete"
                                                  : s.passed
                                                  ? "badge-completed"
                                                  : "badge-failed"
                                              }`}
                                            >
                                              {isReview
                                                ? "Needs review"
                                                : `${s.metric}: ${
                                                    s.passed ? "pass" : "fail"
                                                  }`}
                                            </span>{" "}
                                            <span className="mono muted">
                                              ({s.judge}, value:{" "}
                                              {s.value ?? "null"})
                                            </span>{" "}
                                            <span>{s.rationale}</span>
                                            {s.correction && (
                                              <span
                                                className="badge badge-incomplete"
                                                data-testid={`correction-badge-${res.id}-${s.metric}`}
                                                style={{ marginLeft: "0.45rem" }}
                                              >
                                                Owner:{" "}
                                                {s.correction.passed
                                                  ? "pass"
                                                  : "fail"}{" "}
                                                — {s.correction.reason}
                                              </span>
                                            )}
                                            {isJudgeVerdict &&
                                              correctionsAvailable &&
                                              !isEditing && (
                                                <span
                                                  style={{
                                                    marginLeft: "0.5rem",
                                                  }}
                                                >
                                                  {s.correction ? (
                                                    <button
                                                      type="button"
                                                      className="link-btn small-note"
                                                      disabled={markWorking}
                                                      onClick={() =>
                                                        handleDeleteCorrection(
                                                          res.id,
                                                          s.metric
                                                        )
                                                      }
                                                    >
                                                      Take back mark
                                                    </button>
                                                  ) : (
                                                    <button
                                                      type="button"
                                                      className="link-btn small-note"
                                                      onClick={() => {
                                                        setMarkingKey(key);
                                                        setMarkReason("");
                                                        setMarkError(null);
                                                        setMarkErrorKey(null);
                                                      }}
                                                    >
                                                      This verdict is wrong
                                                    </button>
                                                  )}
                                                </span>
                                              )}
                                            {!isEditing &&
                                              markError &&
                                              markErrorKey === key && (
                                                <div
                                                  className="state-box state-error"
                                                  role="alert"
                                                  data-testid={`correction-error-${res.id}-${s.metric}`}
                                                  style={{ marginTop: "0.4rem" }}
                                                >
                                                  {markError}
                                                </div>
                                              )}
                                            {isEditing && (
                                              <div
                                                style={{ marginTop: "0.4rem" }}
                                                data-testid={`correction-form-${res.id}-${s.metric}`}
                                              >
                                                <div className="controls">
                                                  <label
                                                    className="control-label"
                                                    style={{ flex: 1 }}
                                                  >
                                                    <span>
                                                      Reason (1–500 characters)
                                                    </span>
                                                    <input
                                                      type="text"
                                                      aria-label="Correction reason"
                                                      maxLength={500}
                                                      placeholder="Why is this judge verdict wrong?"
                                                      value={markReason}
                                                      onChange={(e) =>
                                                        setMarkReason(
                                                          e.target.value
                                                        )
                                                      }
                                                    />
                                                  </label>
                                                  <button
                                                    type="button"
                                                    className="btn-primary"
                                                    disabled={markWorking}
                                                    onClick={() =>
                                                      handleSaveCorrection(
                                                        res.id,
                                                        s.metric
                                                      )
                                                    }
                                                  >
                                                    {markWorking
                                                      ? "Saving…"
                                                      : "Save mark"}
                                                  </button>
                                                  <button
                                                    type="button"
                                                    className="btn-secondary"
                                                    disabled={markWorking}
                                                    onClick={() => {
                                                      setMarkingKey(null);
                                                      setMarkReason("");
                                                      setMarkError(null);
                                                      setMarkErrorKey(null);
                                                    }}
                                                  >
                                                    Cancel
                                                  </button>
                                                </div>
                                                {markError &&
                                                  markErrorKey === key && (
                                                    <div
                                                      className="state-box state-error"
                                                      role="alert"
                                                    >
                                                      {markError}
                                                    </div>
                                                  )}
                                              </div>
                                            )}
                                          </li>
                                        );
                                      })}
                                    </ul>
                                  </div>
                                )}
                                <div
                                  className="detail-block"
                                  data-testid="result-debug-plain"
                                >
                                  <strong>Details from the bot</strong>
                                  <DebugPlainView
                                    debug={res.response.debug}
                                    fallbackLatencyMs={res.latency_ms}
                                  />
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
