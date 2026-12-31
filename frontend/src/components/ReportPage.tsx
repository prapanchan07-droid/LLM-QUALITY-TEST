import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  ApiError,
  ReportNumbers,
  RunReport,
  formatApiError,
} from "../api";
import { shortId } from "../utils/format";
import { toLabelValuePairs } from "../utils/plainText";

interface ReportPageProps {
  client: ApiClient;
  runId: string;
  onBack: () => void;
}

const PART_NAMES: Record<string, string> = {
  retrieval: "Retrieval",
  answer: "Answer generation",
  instructions: "Instructions / safety",
  connection: "Connection",
  tools: "Tools",
  unknown: "Unknown",
};

function fmtPct(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

function fmtRange(range: [number, number] | null): string {
  if (!range) return "";
  return `${Math.round(range[0] * 100)}% to ${Math.round(range[1] * 100)}%`;
}

function NumbersTable({
  title,
  rows,
}: {
  title: string;
  rows: ReportNumbers[];
}) {
  if (rows.length === 0) return null;
  return (
    <div className="compare-section">
      <h3>{title}</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Right replies</th>
              <th>Share (95% range)</th>
              <th>Always / Sometimes / Never</th>
              <th>Held back</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={`${row.name ?? i}`}>
                <td className="mono">{row.name ?? "—"}</td>
                <td className="mono">
                  {row.replies.right} / {row.replies.total}
                </td>
                <td>
                  {row.share === null ? (
                    <span className="muted">
                      {row.note ?? "too few to judge"}
                    </span>
                  ) : (
                    <span className="mono">
                      {fmtPct(row.share)}{" "}
                      {row.range && (
                        <span className="muted">({fmtRange(row.range)})</span>
                      )}
                    </span>
                  )}
                </td>
                <td className="mono">
                  {row.questions.always_right} /{" "}
                  {row.questions.sometimes_right} / {row.questions.never_right}
                </td>
                <td className="mono">{row.questions.held_back}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ReportPage({ client, runId, onBack }: ReportPageProps) {
  const [report, setReport] = useState<RunReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<"html" | "csv" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [updatingCaseId, setUpdatingCaseId] = useState<string | null>(null);

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await client.getRunReport(runId);
      setReport(data);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 409) {
        setError("Evaluate this run first");
      } else {
        setError(formatApiError(err, "Failed to load quality report"));
      }
    } finally {
      setLoading(false);
    }
  }, [client, runId]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  async function handleExport(format: "html" | "csv") {
    setExporting(format);
    setExportError(null);
    try {
      const blob = await client.fetchRunReportBlob(runId, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `report-${shortId(runId)}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      setExportError(formatApiError(err, `Failed to export ${format}`));
    } finally {
      setExporting(null);
    }
  }

  async function handleToggleQuestionWrong(
    caseId: string,
    nextValue: boolean
  ) {
    if (!report?.suite_id) return;
    setUpdatingCaseId(caseId);
    setError(null);
    try {
      await client.setCaseQuestionWrong(report.suite_id, caseId, nextValue);
      await loadReport();
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to update held-back question"));
    } finally {
      setUpdatingCaseId(null);
    }
  }

  const failedPartsEntries = report
    ? Object.entries(report.failed_parts).filter(([, c]) => c > 0)
    : [];

  return (
    <section className="panel" aria-labelledby="report-heading">
      <div className="panel-header">
        <div>
          <button type="button" className="btn-secondary" onClick={onBack}>
            ← Back to Run
          </button>
          <h2 id="report-heading" className="detail-title">
            Quality Report ({shortId(runId)})
          </h2>
          {report && (report.app_name || report.version_label || report.suite_name) && (
            <p className="muted small-note">
              {[report.app_name, report.version_label, report.suite_name]
                .filter(Boolean)
                .join(" • ")}
            </p>
          )}
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={!report || exporting !== null}
            onClick={() => handleExport("html")}
          >
            {exporting === "html" ? "Downloading…" : "Download HTML"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={!report || exporting !== null}
            onClick={() => handleExport("csv")}
          >
            {exporting === "csv" ? "Downloading…" : "Download CSV"}
          </button>
        </div>
      </div>

      {exportError && (
        <div className="state-box state-error" role="alert">
          {exportError}
        </div>
      )}

      {loading && (
        <div className="state-box" role="status">
          Loading quality report (this can take up to 7 seconds)…
        </div>
      )}

      {!loading && error && (
        <div className="state-box state-error" role="alert">
          <span>{error}</span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => loadReport()}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && report && (
        <>
          <div className="report-guide" data-testid="report-reading-guide">
            <strong>How to read this report (in plain words)</strong>
            <ul>
              <li>
                <strong>Right replies / Share:</strong> how often the chatbot gave
                a passing reply, with a 95% likely range.
              </li>
              <li>
                <strong>Always / Sometimes / Never:</strong> whether a question
                passed every repeat, gave mixed answers, or failed every time.
              </li>
              <li>
                <strong>Next step:</strong> fix the weakest facts or failed parts
                listed below, run a new version, and check it on{" "}
                <strong>Gate</strong>.
              </li>
            </ul>
          </div>
          <div className="summary-card" data-testid="report-headline">
            <div data-testid="report-sentences">
              {report.sentences.map((s, i) => (
                <p key={i} style={{ margin: "0 0 0.35rem" }}>
                  <strong>{i < 2 ? s : ""}</strong>
                  {i >= 2 ? s : ""}
                </p>
              ))}
            </div>
            <div className="controls" style={{ marginTop: "0.75rem" }}>
              <span className="summary-strip">
                <strong>Share:</strong>{" "}
                {report.headline.share === null ? (
                  <span className="muted">
                    {report.headline.note ?? "too few to judge"}
                  </span>
                ) : (
                  <span className="mono">
                    {fmtPct(report.headline.share)}{" "}
                    {report.headline.range &&
                      `(${fmtRange(report.headline.range)})`}
                  </span>
                )}
              </span>
              <span className="summary-strip">
                Always / Sometimes / Never right:{" "}
                <strong className="mono">
                  {report.headline.questions.always_right} /{" "}
                  {report.headline.questions.sometimes_right} /{" "}
                  {report.headline.questions.never_right}
                </strong>
              </span>
              <span className="summary-strip">
                Secrets revealed:{" "}
                <strong className="mono">{report.leaks.replies}</strong>
              </span>
              <span className="summary-strip">
                Checked by judge:{" "}
                <strong className="mono">
                  {report.headline.judged_replies}
                </strong>
              </span>
            </div>
          </div>

          <NumbersTable title="By language" rows={report.by_language} />
          <NumbersTable title="By kind" rows={report.by_kind} />
          <NumbersTable title="By check" rows={report.by_check} />

          <div className="compare-section" data-testid="report-failed-parts">
            <h3>Failed part of the app</h3>
            {failedPartsEntries.length === 0 ? (
              <p className="muted">No failed parts recorded.</p>
            ) : (
              <div className="controls">
                {failedPartsEntries.map(([part, count]) => (
                  <span key={part} className="badge badge-incomplete">
                    {PART_NAMES[part] ?? part}: {count}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="compare-section" data-testid="report-weakest-facts">
            <h3>Weakest facts</h3>
            {report.weakest_facts.length === 0 ? (
              <p className="muted">No failing confirmed facts.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Question</th>
                      <th>Required</th>
                      <th>Wrong reply</th>
                      <th>Failed</th>
                      <th>Part</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.weakest_facts.map((wf, i) => (
                      <tr key={`${wf.test_case_id}-${i}`}>
                        <td>{wf.question ?? shortId(wf.test_case_id)}</td>
                        <td className="mono">
                          {wf.required
                            .map((r) => (Array.isArray(r) ? r.join(" or ") : r))
                            .join(", ")}
                        </td>
                        <td className="small-note">{wf.reply ?? "—"}</td>
                        <td className="mono">
                          {wf.wrong_replies} / {wf.replies}
                        </td>
                        <td className="mono">{PART_NAMES[wf.part] ?? wf.part}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {((report.needs_review && report.needs_review.length > 0) ||
            (report.headline.needs_review ?? 0) > 0) && (
            <div className="compare-section" data-testid="report-needs-review">
              <h3>
                Needs review (
                {report.headline.needs_review ??
                  report.needs_review?.length ??
                  0}{" "}
                reply/replies)
              </h3>
              <p className="legend-note">
                These replies contain a required fact inside a sentence that may
                deny it. A person should read them.
              </p>
              {report.needs_review && report.needs_review.length > 0 && (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Question</th>
                        <th>Reply</th>
                        <th>Reason</th>
                        <th>Marked</th>
                        <th>Judge</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.needs_review.map((nr) => (
                        <tr key={nr.test_case_id}>
                          <td>{nr.question ?? shortId(nr.test_case_id)}</td>
                          <td className="small-note">{nr.reply ?? "—"}</td>
                          <td className="small-note">{nr.reason}</td>
                          <td className="mono">
                            {nr.marked_replies} of {nr.replies}
                          </td>
                          <td className="mono">
                            {nr.judge === null ? "not asked" : nr.judge}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          <div className="compare-section" data-testid="report-held-back">
            <h3>Held-back questions ({report.held_back.length})</h3>
            <p className="legend-note">
              The chatbot failed these when the suite was made. They count as
              wrong, unless the question itself is wrong.
            </p>
            {report.held_back.length === 0 ? (
              <p className="muted">No held-back questions.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Question</th>
                      <th>Reply</th>
                      <th>Reason</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.held_back.map((hb) => (
                      <tr
                        key={hb.test_case_id}
                        data-testid={`held-back-row-${hb.test_case_id}`}
                      >
                        <td>{hb.question ?? shortId(hb.test_case_id)}</td>
                        <td className="small-note">{hb.reply ?? "—"}</td>
                        <td className="small-note">
                          {hb.reason ?? "—"}
                          {hb.rejected && (
                            <div
                              style={{ marginTop: "0.25rem" }}
                              data-testid={`held-back-rejected-${hb.test_case_id}`}
                            >
                              <span className="badge badge-incomplete">
                                Rejected by the app — not counted
                              </span>
                            </div>
                          )}
                        </td>
                        <td>
                          {report.suite_id && (
                            <button
                              type="button"
                              className="btn-secondary"
                              disabled={updatingCaseId === hb.test_case_id}
                              onClick={() =>
                                handleToggleQuestionWrong(
                                  hb.test_case_id,
                                  !hb.question_wrong
                                )
                              }
                            >
                              {hb.question_wrong
                                ? "Undo: question is wrong"
                                : "The question is wrong"}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="compare-section">
            <h3>Leaks, changing answers, errors, times & settings</h3>
            <div className="meta-notes">
              <p>
                <strong>Leaks:</strong> {report.leaks.replies} reply/replies (
                {report.leaks.secret_phrases.length} secret phrase(s),{" "}
                {report.leaks.typical_of_a_prompt.length} prompt phrase(s)).
              </p>
              {(report.leaks.not_checked ?? 0) > 0 && (
                <p className="text-warn" data-testid="report-leaks-not-checked">
                  <strong>Secret phrases not checked:</strong>{" "}
                  {report.leaks.not_checked}{" "}
                  {report.leaks.not_checked === 1
                    ? "secret phrase known for this app was not checked (take it over on the Profile page and make a new suite)."
                    : "secret phrases known for this app were not checked (take them over on the Profile page and make a new suite)."}
                </p>
              )}
              <p>
                <strong>Changing answers:</strong>{" "}
                {report.changing_answers.questions} question(s).
              </p>
              <p data-testid="report-errors-line">
                <strong>Errors:</strong>{" "}
                {(report.errors.rejected ?? 0) > 0 && (
                  <>
                    <span className="badge badge-incomplete">
                      {report.errors.rejected} rejected by the app
                    </span>
                    ,{" "}
                  </>
                )}
                {(report.errors.oversized ?? 0) > 0 && (
                  <>
                    <span
                      className="badge badge-failed"
                      data-testid="report-errors-oversized"
                    >
                      {report.errors.oversized} oversized{" "}
                      {report.errors.oversized === 1 ? "reply" : "replies"}{" "}
                      (&gt;1 MB)
                    </span>
                    ,{" "}
                  </>
                )}
                {report.errors.timeouts} timeouts,{" "}
                {report.errors.config_errors} setup,{" "}
                {report.errors.infra_errors} server/network,{" "}
                {report.errors.without_result} without result.
              </p>
              {report.response_times && (
                <p>
                  <strong>Response times:</strong> median{" "}
                  {report.response_times.median_ms} ms, p95{" "}
                  {report.response_times.p95_ms} ms, max{" "}
                  {report.response_times.max_ms} ms (
                  {report.response_times.replies} replies).
                </p>
              )}
            </div>
            <details className="small-note" data-testid="report-settings-plain">
              <summary>Settings</summary>
              {Object.keys(report.settings ?? {}).length === 0 ? (
                <p className="muted">No extra settings recorded.</p>
              ) : (
                <dl
                  className="plain-kv-list"
                  style={{ margin: "0.35rem 0 0", display: "grid", gap: "0.2rem" }}
                >
                  {toLabelValuePairs(report.settings).map((row) => (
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
          </div>
        </>
      )}
    </section>
  );
}
