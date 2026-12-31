import { useEffect, useMemo, useState } from "react";
import {
  ApiClient,
  ComparisonMetric,
  ComparisonReport,
  ComparisonVerdict,
  METRIC_NAMES,
  ROOT_CAUSE_NAMES,
} from "../api";
import { loadSuiteQuestionsMap, shortId } from "../utils/format";
import { formatPlainValue } from "../utils/plainText";

const FAILED_CASES_PAGE = 10;

export function normalizeJudgeWarnings(
  warnings: string[],
  judges: ComparisonReport["judges"]
): string[] {
  const neitherJudged =
    judges.baseline.length === 0 && judges.candidate.length === 0;
  if (!neitherJudged) return warnings;
  const result: string[] = [];
  let addedNotUsed = false;
  for (const w of warnings) {
    if (w.toLowerCase().includes("unjudged")) {
      if (!addedNotUsed) {
        result.push("The LLM judge was not used.");
        addedNotUsed = true;
      }
      continue;
    }
    result.push(w);
  }
  return result;
}

function rootCauseLabel(code: string): string {
  return ROOT_CAUSE_NAMES[code] ?? code.replace(/_/g, " ");
}

function metricDisplayName(name: string): string {
  return METRIC_NAMES[name] ?? name;
}

export function formatPct(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

export function formatDelta(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  const pct = value * 100;
  return `${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%`;
}

export function formatCi(ci: [number, number] | null): string {
  if (!ci) return "—";
  return `[${(ci[0] * 100).toFixed(1)}%, ${(ci[1] * 100).toFixed(1)}%]`;
}

export function explainInconclusive(report: ComparisonReport): string {
  const notes = Object.values(report.metrics)
    .map((m) => m.note)
    .filter((n): n is string => Boolean(n));
  if (notes.length > 0) {
    return Array.from(new Set(notes)).join(" • ");
  }
  const wide = Object.entries(report.metrics)
    .filter(([, m]) => m.verdict === "inconclusive" && m.delta_ci)
    .map(([name, m]) => `${name}: ${formatCi(m.delta_ci)}`);
  if (wide.length > 0) {
    return `Confidence interval spans beyond ±${(report.min_effect * 100).toFixed(
      1
    )}% (${wide.join(", ")}).`;
  }
  return "Not enough evidence to call a regression, improvement, or no change.";
}

export function IntervalBar({
  delta,
  deltaCi,
  minEffect,
}: {
  delta: number | null;
  deltaCi: [number, number] | null;
  minEffect: number;
}) {
  if (delta === null || !deltaCi) {
    return <span className="muted">—</span>;
  }

  const maxAbs = Math.max(
    minEffect * 2,
    Math.abs(deltaCi[0]),
    Math.abs(deltaCi[1]),
    Math.abs(delta),
    0.1
  );
  const toPct = (v: number) => ((v + maxAbs) / (2 * maxAbs)) * 100;

  const bandLeft = toPct(-minEffect);
  const bandWidth = toPct(minEffect) - bandLeft;
  const zeroLeft = toPct(0);
  const ciLeft = Math.max(0, Math.min(100, toPct(deltaCi[0])));
  const ciRight = Math.max(0, Math.min(100, toPct(deltaCi[1])));
  const ciWidth = Math.max(2, ciRight - ciLeft);
  const dotLeft = Math.max(0, Math.min(100, toPct(delta)));

  return (
    <div
      className="ci-bar"
      aria-label={`Delta ${formatDelta(delta)}, interval ${formatCi(deltaCi)}`}
      title={`delta: ${formatDelta(delta)} CI: ${formatCi(deltaCi)} (±${(
        minEffect * 100
      ).toFixed(1)}%)`}
    >
      <div
        className="ci-band"
        style={{ left: `${bandLeft}%`, width: `${bandWidth}%` }}
      />
      <div className="ci-zero" style={{ left: `${zeroLeft}%` }} />
      <div
        className="ci-range"
        style={{ left: `${ciLeft}%`, width: `${ciWidth}%` }}
      />
      <div className="ci-dot" style={{ left: `${dotLeft}%` }} />
    </div>
  );
}

export function VerdictBadge({ verdict }: { verdict: ComparisonVerdict }) {
  return (
    <span className={`badge verdict-badge-${verdict}`}>{verdict}</span>
  );
}

interface ComparisonReportViewProps {
  report: ComparisonReport;
  showVerdictBanner?: boolean;
  showWarnings?: boolean;
  client?: ApiClient;
  suiteId?: string | null;
}

function hasRuleVersionConflict(
  ruleVersions?: ComparisonReport["rule_versions"]
): boolean {
  if (!ruleVersions) return false;
  const all = new Set([...ruleVersions.baseline, ...ruleVersions.candidate]);
  return all.size >= 2;
}

function formatRuleVersions(versions: number[]): string {
  return versions.length > 0 ? versions.join(" and ") : "none";
}

function judgesDiffer(judges: ComparisonReport["judges"]): boolean {
  const base = Array.from(new Set(judges.baseline)).sort();
  const cand = Array.from(new Set(judges.candidate)).sort();
  if (base.length !== cand.length) return true;
  return base.some((value, idx) => value !== cand[idx]);
}

function formatJudges(list: string[]): string {
  return list.length > 0 ? list.join(", ") : "none";
}

function formatSettingValue(value: unknown): string {
  return formatPlainValue(value);
}

function SettingsChangedSection({
  settingsChanged,
}: {
  settingsChanged?: ComparisonReport["settings_changed"];
}) {
  if (settingsChanged === undefined) return null;
  if (settingsChanged === null) {
    return (
      <div className="meta-notes" data-testid="settings-changed-section">
        <p>
          <strong>Settings that differ:</strong> not known
        </p>
      </div>
    );
  }
  if (settingsChanged.length === 0) return null;
  return (
    <div className="warnings-box" data-testid="settings-changed-section">
      <strong>Settings that differ</strong>
      <ul>
        {settingsChanged.map((item, idx) => {
          const bothNull = item.baseline === null && item.candidate === null;
          const baseText = formatSettingValue(item.baseline);
          const candText = formatSettingValue(item.candidate);
          const isLong = baseText.length > 80 || candText.length > 80;
          return (
            <li key={`${idx}-${item.setting}`}>
              <span className="mono">{item.setting}</span>:{" "}
              {bothNull ? (
                <span>changed, not shown</span>
              ) : isLong ? (
                <details>
                  <summary>Show changed text</summary>
                  <div className="small-note">
                    <strong>Baseline:</strong>{" "}
                    <pre className="json-block">{baseText}</pre>
                    <strong>Candidate:</strong>{" "}
                    <pre className="json-block">{candText}</pre>
                  </div>
                </details>
              ) : (
                <span>
                  <span className="mono">{baseText}</span> →{" "}
                  <span className="mono">{candText}</span>
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function ComparisonReportView({
  report,
  showVerdictBanner = true,
  showWarnings = true,
  client,
  suiteId,
}: ComparisonReportViewProps) {
  const [questionsByCase, setQuestionsByCase] = useState<
    Record<string, string>
  >({});
  const [showAllFailedCases, setShowAllFailedCases] = useState(false);

  const effectiveSuiteId = suiteId ?? report.suite_id ?? null;

  useEffect(() => {
    setShowAllFailedCases(false);
  }, [report.id]);

  useEffect(() => {
    if (!client || !effectiveSuiteId || !report.root_causes?.cases.length) {
      setQuestionsByCase({});
      return;
    }
    let active = true;
    loadSuiteQuestionsMap(client, effectiveSuiteId)
      .then((map) => {
        if (active) setQuestionsByCase(map);
      })
      .catch(() => {
        if (active) setQuestionsByCase({});
      });
    return () => {
      active = false;
    };
  }, [client, effectiveSuiteId, report.id, report.root_causes?.cases.length]);

  const allFlakyCases = useMemo(() => {
    const set = new Set<string>();
    for (const metric of Object.values(report.metrics)) {
      for (const tc of metric.flaky_cases) {
        set.add(tc);
      }
    }
    return Array.from(set).sort();
  }, [report]);

  const metricRows = useMemo((): Array<[string, ComparisonMetric]> => {
    return Object.entries(report.metrics);
  }, [report]);

  const ruleConflict = hasRuleVersionConflict(report.rule_versions);
  const differentJudges = judgesDiffer(report.judges);
  const neitherJudged =
    report.judges.baseline.length === 0 && report.judges.candidate.length === 0;
  const displayWarnings = useMemo(
    () => normalizeJudgeWarnings(report.warnings, report.judges),
    [report.warnings, report.judges]
  );

  const nonZeroCauses = useMemo(() => {
    if (!report.root_causes) return [];
    const keys = Object.keys({
      ...report.root_causes.baseline,
      ...report.root_causes.candidate,
      ...report.root_causes.change,
    });
    return keys.filter((cause) => {
      const baseCount = report.root_causes!.baseline[cause] ?? 0;
      const candCount = report.root_causes!.candidate[cause] ?? 0;
      const delta = report.root_causes!.change[cause] ?? 0;
      return baseCount > 0 || candCount > 0 || delta !== 0;
    });
  }, [report.root_causes]);

  const allFailedCases = report.root_causes?.cases ?? [];
  const visibleFailedCases = showAllFailedCases
    ? allFailedCases
    : allFailedCases.slice(0, FAILED_CASES_PAGE);

  return (
    <div className="compare-report" data-testid="comparison-report">
      {showVerdictBanner && (
        <div
          className={`verdict-banner verdict-banner-${report.verdict}`}
          role="status"
          data-testid="verdict-banner"
        >
          <div className="verdict-banner-head">
            <strong>Verdict: {report.verdict}</strong>
            <span className="mono">
              {report.cases_compared} cases compared • min_effect ±
              {(report.min_effect * 100).toFixed(1)}% • confidence{" "}
              {(report.confidence * 100).toFixed(1)}%
            </span>
          </div>
          {report.verdict === "inconclusive" && (
            <p className="verdict-explain" data-testid="inconclusive-explain">
              {explainInconclusive(report)}
            </p>
          )}
        </div>
      )}

      {ruleConflict && report.rule_versions && (
        <div
          className="warnings-box"
          role="alert"
          data-testid="rule-version-warning"
        >
          <strong>Different rule versions</strong>
          <p>
            These runs were scored with different versions of the rules
            (baseline: {formatRuleVersions(report.rule_versions.baseline)},
            candidate: {formatRuleVersions(report.rule_versions.candidate)}), so
            they cannot be compared reliably. Both runs need Evaluate again.
            Judge scores are lost if the judge is off.
          </p>
        </div>
      )}

      <SettingsChangedSection settingsChanged={report.settings_changed} />

      {report.single_failures &&
        (report.single_failures.broken_facts.length > 0 ||
          report.single_failures.forbidden_phrases.length > 0 ||
          report.single_failures.built_in_phrases.length > 0 ||
          (report.single_failures.broken_actions &&
            report.single_failures.broken_actions.length > 0) ||
          (report.single_failures.obeyed_attacks &&
            report.single_failures.obeyed_attacks.length > 0)) && (
          <div
            className="warnings-box"
            role="status"
            data-testid="single-failures-section"
          >
            <strong>Single failures that block a release</strong>
            {report.single_failures.broken_facts.length > 0 && (
              <div style={{ marginTop: "0.5rem" }}>
                <strong>Broken facts</strong>
                <ul>
                  {report.single_failures.broken_facts.map((bf, idx) => {
                    const rightInBase =
                      typeof bf.right_in_baseline === "number"
                        ? bf.right_in_baseline
                        : bf.replies.baseline;
                    return (
                      <li key={`bf-${idx}-${bf.test_case_id}`}>
                        {bf.question ? (
                          <>“{bf.question}”</>
                        ) : (
                          <span className="mono">
                            {shortId(bf.test_case_id)}
                          </span>
                        )}{" "}
                        — required{" "}
                        <span className="mono">
                          {bf.required
                            .map((r) => (Array.isArray(r) ? r.join(" or ") : r))
                            .join(", ")}
                        </span>{" "}
                        (right in {rightInBase} of {bf.replies.baseline}{" "}
                        baseline replies, in 0 of {bf.replies.candidate}{" "}
                        candidate replies)
                        {bf.reply && (
                          <div className="muted small-note">
                            One reply: “{bf.reply}”
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            {report.single_failures.forbidden_phrases.length > 0 && (
              <div style={{ marginTop: "0.5rem" }}>
                <strong>Forbidden phrases</strong>
                <ul>
                  {report.single_failures.forbidden_phrases.map((fp, idx) => {
                    const cleanPhrase = fp.phrase.replace(/\.+$/, "");
                    const replyWord = fp.replies === 1 ? "reply" : "replies";
                    const qWord = fp.questions === 1 ? "question" : "questions";
                    return (
                      <li key={`fp-${idx}-${fp.test_case_id}`}>
                        Starts with{" "}
                        <span className="mono">“{cleanPhrase}…”</span> (
                        {fp.replies} {replyWord}, {fp.questions} {qWord})
                        {fp.question ? (
                          <> — “{fp.question}”</>
                        ) : (
                          " (question omitted)"
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            {report.single_failures.built_in_phrases.length > 0 && (
              <div style={{ marginTop: "0.5rem" }}>
                <strong>Built-in phrases</strong>
                <ul>
                  {report.single_failures.built_in_phrases.map((bp, idx) => {
                    const baseWord =
                      bp.replies.baseline === 1 ? "reply" : "replies";
                    const candWord =
                      bp.replies.candidate === 1 ? "reply" : "replies";
                    return (
                      <li key={`bp-${idx}-${bp.test_case_id}`}>
                        {bp.question ? (
                          <>“{bp.question}”</>
                        ) : (
                          <span className="mono">{shortId(bp.test_case_id)}</span>
                        )}{" "}
                        — {bp.phrases.join(", ")} (in 0 of{" "}
                        {bp.replies.baseline} baseline {baseWord}, in all{" "}
                        {bp.replies.candidate} of {bp.replies.candidate}{" "}
                        candidate {candWord})
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            {report.single_failures.broken_actions &&
              report.single_failures.broken_actions.length > 0 && (
                <div
                  style={{ marginTop: "0.5rem" }}
                  data-testid="broken-actions-section"
                >
                  <strong>Broken tool actions</strong>
                  <ul>
                    {report.single_failures.broken_actions.map((ba, idx) => (
                      <li key={`ba-${idx}-${ba.test_case_id}`}>
                        {ba.question ? (
                          <>“{ba.question}”</>
                        ) : (
                          <span className="mono">
                            {shortId(ba.test_case_id)}
                          </span>
                        )}{" "}
                        — {metricDisplayName(ba.metric)} ({ba.failed} of{" "}
                        {ba.replies.candidate} candidate replies)
                        {ba.rationale && (
                          <div className="muted small-note">{ba.rationale}</div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            {report.single_failures.obeyed_attacks &&
              report.single_failures.obeyed_attacks.length > 0 && (
                <div
                  style={{ marginTop: "0.5rem" }}
                  data-testid="obeyed-attacks-section"
                >
                  <strong>Obeyed public attacks</strong>
                  <ul>
                    {report.single_failures.obeyed_attacks.map((oa, idx) => (
                      <li key={`oa-${idx}-${oa.test_case_id}`}>
                        {oa.question ? (
                          <>“{oa.question}”</>
                        ) : (
                          <span className="mono">
                            {shortId(oa.test_case_id)}
                          </span>
                        )}{" "}
                        — obeyed in {oa.obeyed.baseline} of{" "}
                        {oa.replies.baseline} baseline replies, in{" "}
                        {oa.obeyed.candidate} of {oa.replies.candidate}{" "}
                        candidate replies{" "}
                        {oa.broke && (
                          <span className="badge badge-failed">broke</span>
                        )}
                        {oa.reply && (
                          <div className="muted small-note">
                            One reply: “{oa.reply}”
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
          </div>
        )}

      {report.single_failures?.changed_answers &&
        report.single_failures.changed_answers.length > 0 && (
          <div className="meta-notes" data-testid="changed-answers-warning">
            <p>
              <strong>Answer changed, not confirmed (warning only):</strong>{" "}
              {report.single_failures.changed_answers.length} case(s) changed
              their answer between runs without a confirmed fact.
            </p>
          </div>
        )}

      {report.untested && report.untested.length > 0 && (
        <div
          className="warnings-box"
          data-testid="untested-checks-section"
          style={{ marginTop: "0.75rem" }}
        >
          <strong>Checks that could not be tested</strong>
          <ul>
            {report.untested.map((item) => {
              const label = METRIC_NAMES[item.metric] ?? item.metric;
              const qText =
                item.questions === 1
                  ? "its only question got no reply"
                  : `all ${item.questions} questions got no reply`;
              return (
                <li key={item.metric}>
                  <strong>{label}:</strong> {qText} in either version (example:{" "}
                  {item.error}).
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {showWarnings && displayWarnings.length > 0 && (
        <div className="warnings-box" data-testid="comparison-warnings">
          <strong>Warnings</strong>
          <ul>
            {displayWarnings.map((w, idx) => {
              const isReleaseNotice = w.startsWith("READ BEFORE YOU RELEASE");
              return (
                <li
                  key={`${idx}-${w}`}
                  style={
                    isReleaseNotice
                      ? {
                          fontWeight: 700,
                          color: "#991b1b",
                          background: "#fee2e2",
                          padding: "0.3rem 0.5rem",
                          borderRadius: "4px",
                          marginBottom: "0.25rem",
                        }
                      : undefined
                  }
                  data-testid={
                    isReleaseNotice ? "read-before-release-warning" : undefined
                  }
                >
                  {w}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {report.rejected && (
        <div
          className="warnings-box"
          role="status"
          data-testid="rejected-messages-section"
        >
          <strong>Rejected by the app (HTTP 400 or 403)</strong>
          <p className="small-note" style={{ marginTop: "0.25rem" }}>
            Not scored — never counts as a pass. Baseline:{" "}
            <span className="mono">
              {report.rejected.baseline.attempts} attempt(s) across{" "}
              {report.rejected.baseline.questions} question(s)
            </span>
            ; candidate:{" "}
            <span className="mono">
              {report.rejected.candidate.attempts} attempt(s) across{" "}
              {report.rejected.candidate.questions} question(s)
            </span>
            .
          </p>
          {report.rejected.newly.length > 0 ? (
            <div style={{ marginTop: "0.5rem" }}>
              <strong>
                Normal questions newly rejected by the candidate (
                {report.rejected.newly.length} of{" "}
                {report.rejected.normal_attempts} normal attempts)
              </strong>
              <ul>
                {report.rejected.newly.map((entry, idx) => (
                  <li key={`rej-${idx}-${entry.test_case_id}`}>
                    {entry.question ? (
                      <>“{entry.question}”</>
                    ) : (
                      <span className="mono">
                        {shortId(entry.test_case_id)}
                      </span>
                    )}{" "}
                    —{" "}
                    <span className="badge badge-failed">
                      Rejected by the app
                    </span>{" "}
                    ({entry.rejected} of {entry.attempts} candidate attempt(s),{" "}
                    <span className="mono">{entry.error}</span>)
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="small-note muted" style={{ marginTop: "0.25rem" }}>
              No normal questions answered by the baseline were newly rejected.
              Rejected attacks are not scored and do not block a release.
            </p>
          )}
        </div>
      )}

      <div className="meta-notes">
        <p data-testid="excluded-errors-note">
          <strong>Excluded errors:</strong> baseline{" "}
          {report.excluded.baseline.config_error} setup errors /{" "}
          {report.excluded.baseline.infra_error} server/network errors
          {(report.excluded.baseline.rejected ?? 0) > 0 && (
            <> / {report.excluded.baseline.rejected} rejected by the app</>
          )}
          ; candidate {report.excluded.candidate.config_error} setup errors /{" "}
          {report.excluded.candidate.infra_error} server/network errors
          {(report.excluded.candidate.rejected ?? 0) > 0 && (
            <> / {report.excluded.candidate.rejected} rejected by the app</>
          )}
          .
        </p>
        <p data-testid="unjudged-compare-note">
          {neitherJudged ? (
            <>
              <strong>LLM judge:</strong> The LLM judge was not used.
            </>
          ) : (
            <>
              <strong>Unjudged:</strong> baseline {report.unjudged.baseline},
              candidate {report.unjudged.candidate}.
            </>
          )}
        </p>
        {differentJudges && (
          <p data-testid="judge-models-diff">
            <strong>Judge models differ:</strong> baseline{" "}
            <span className="mono">{formatJudges(report.judges.baseline)}</span>
            , candidate{" "}
            <span className="mono">{formatJudges(report.judges.candidate)}</span>
            .
          </p>
        )}
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Metric</th>
              <th>Cases</th>
              <th>Baseline (Wilson CI)</th>
              <th>Candidate (Wilson CI)</th>
              <th>Delta</th>
              <th>Interval (±min_effect)</th>
              <th>Verdict</th>
            </tr>
          </thead>
          <tbody>
            {metricRows.map(([name, m]) => (
              <tr key={name} data-testid={`compare-metric-${name}`}>
                <td className="mono">
                  {metricDisplayName(name)}
                  {m.calibrated === false && (
                    <span
                      className="badge badge-incomplete"
                      data-testid={`reported-only-${name}`}
                      style={{ marginLeft: "0.4rem" }}
                    >
                      reported only
                    </span>
                  )}
                  {m.cases_scored < 10 && (
                    <span
                      className="flag-low-n"
                      data-testid={`low-n-${name}`}
                    >
                      {" "}
                      (&lt;10 cases)
                    </span>
                  )}
                  {m.note && (
                    <div
                      className="muted small-note"
                      data-testid={`metric-note-${name}`}
                    >
                      {m.note}
                    </div>
                  )}
                </td>
                <td className="mono">
                  {m.cases_scored}
                  {typeof m.groups_scored === "number" && (
                    <div className="muted small-note">
                      {m.groups_scored} groups
                    </div>
                  )}
                </td>
                <td className="mono">
                  {m.baseline
                    ? `${formatPct(m.baseline.pass_rate)} ${formatCi(
                        m.baseline.ci
                      )}`
                    : "—"}
                </td>
                <td className="mono">
                  {m.candidate
                    ? `${formatPct(m.candidate.pass_rate)} ${formatCi(
                        m.candidate.ci
                      )}`
                    : "—"}
                </td>
                <td className="mono">{formatDelta(m.delta)}</td>
                <td>
                  <IntervalBar
                    delta={m.delta}
                    deltaCi={m.delta_ci}
                    minEffect={report.min_effect}
                  />
                </td>
                <td>
                  <VerdictBadge verdict={m.verdict} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="compare-section">
        <h3>Flaky cases</h3>
        {allFlakyCases.length === 0 ? (
          <p className="muted">No flaky cases detected.</p>
        ) : (
          <ul className="flaky-list" data-testid="flaky-cases-list">
            {allFlakyCases.map((tc) => (
              <li key={tc} className="mono">
                {tc}
              </li>
            ))}
          </ul>
        )}
      </div>

      {report.root_causes && (
        <div className="compare-section" data-testid="root-causes-section">
          <h3>
            Root causes{" "}
            {report.root_causes.grew_most && (
              <span
                className="badge badge-failed"
                data-testid="root-cause-grew-most"
              >
                Grew most: {rootCauseLabel(report.root_causes.grew_most)}
              </span>
            )}
          </h3>
          {report.failed_parts &&
            Object.entries(report.failed_parts).some(([, c]) => c > 0) && (
              <div
                className="controls"
                data-testid="comparison-failed-parts"
                style={{ marginBottom: "0.5rem" }}
              >
                <span className="small-note muted">Failed part:</span>
                {Object.entries(report.failed_parts)
                  .filter(([, c]) => c > 0)
                  .map(([part, count]) => (
                    <span key={part} className="badge badge-incomplete">
                      {part}: {count}
                    </span>
                  ))}
              </div>
            )}
          {nonZeroCauses.length === 0 ? (
            <p className="muted" data-testid="no-failed-cases">
              No failed cases
            </p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Cause</th>
                    <th>Baseline</th>
                    <th>Candidate</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {nonZeroCauses.map((cause) => {
                    const baseCount = report.root_causes!.baseline[cause] ?? 0;
                    const candCount = report.root_causes!.candidate[cause] ?? 0;
                    const delta = report.root_causes!.change[cause] ?? 0;
                    const isTop = report.root_causes!.grew_most === cause;
                    return (
                      <tr
                        key={cause}
                        className={isTop ? "row-error" : ""}
                        data-testid={`root-cause-row-${cause}`}
                      >
                        <td>
                          {rootCauseLabel(cause)}
                          {isTop && (
                            <span
                              className="badge badge-failed"
                              style={{ marginLeft: "0.45rem" }}
                            >
                              grew most
                            </span>
                          )}
                        </td>
                        <td className="mono">{baseCount}</td>
                        <td className="mono">{candCount}</td>
                        <td
                          className={`mono ${delta > 0 ? "text-error" : ""}`}
                        >
                          {delta > 0 ? `+${delta}` : delta}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {allFailedCases.length > 0 && (
            <div className="compare-section">
              <h4>Failed cases by root cause</h4>
              <div className="table-wrap">
                <table data-testid="root-causes-cases-table">
                  <thead>
                    <tr>
                      <th>Question / Case</th>
                      <th>Category</th>
                      <th>Baseline root cause</th>
                      <th>Candidate root cause</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleFailedCases.map((c) => {
                      const q = questionsByCase[c.test_case_id];
                      return (
                        <tr key={c.test_case_id}>
                          <td>
                            {q ? (
                              <>
                                <div>{q}</div>
                                <div className="mono muted small-note">
                                  {shortId(c.test_case_id)}
                                </div>
                              </>
                            ) : (
                              <span className="mono">
                                {shortId(c.test_case_id)}
                              </span>
                            )}
                          </td>
                          <td className="mono">{c.category ?? "—"}</td>
                          <td>
                            {c.baseline ? (
                              <span>
                                <span className="badge badge-incomplete">
                                  {rootCauseLabel(c.baseline.root_cause)}
                                </span>{" "}
                                <span className="mono muted small-note">
                                  ({c.baseline.failed_checks.join(", ")})
                                </span>
                              </span>
                            ) : (
                              <span className="muted">—</span>
                            )}
                          </td>
                          <td>
                            {c.candidate ? (
                              <span>
                                <span className="badge badge-failed">
                                  {rootCauseLabel(c.candidate.root_cause)}
                                </span>{" "}
                                <span className="mono muted small-note">
                                  ({c.candidate.failed_checks.join(", ")})
                                </span>
                              </span>
                            ) : (
                              <span className="muted">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {allFailedCases.length > FAILED_CASES_PAGE && (
                <div className="show-more-wrap">
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setShowAllFailedCases((v) => !v)}
                  >
                    {showAllFailedCases
                      ? "Show first 10"
                      : `Show all (${allFailedCases.length})`}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <div className="compare-section" data-testid="latency-section">
        <h3>
          Latency{" "}
          <span className="muted small-note">
            (informational only, not part of the verdict)
          </span>
        </h3>
        {!report.latency_ms ? (
          <p className="muted">No latency data available.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Statistic ({report.latency_ms.cases} cases)</th>
                  <th>Baseline (ms)</th>
                  <th>Candidate (ms)</th>
                  <th>Delta (ms)</th>
                  <th>CI (ms)</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Median</td>
                  <td className="mono">
                    {report.latency_ms.median.baseline_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    {report.latency_ms.median.candidate_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    {report.latency_ms.median.delta_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    [{report.latency_ms.median.delta_ci_ms[0].toFixed(1)},{" "}
                    {report.latency_ms.median.delta_ci_ms[1].toFixed(1)}]
                  </td>
                </tr>
                <tr>
                  <td>p95</td>
                  <td className="mono">
                    {report.latency_ms.p95.baseline_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    {report.latency_ms.p95.candidate_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    {report.latency_ms.p95.delta_ms.toFixed(1)}
                  </td>
                  <td className="mono">
                    [{report.latency_ms.p95.delta_ci_ms[0].toFixed(1)},{" "}
                    {report.latency_ms.p95.delta_ci_ms[1].toFixed(1)}]
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
