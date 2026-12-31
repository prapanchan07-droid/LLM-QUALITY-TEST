import { useCallback, useEffect, useState } from "react";
import {
  ApiClient,
  AppListItem,
  SuiteCaseItem,
  SuiteListItem,
  formatApiError,
} from "../api";
import { pickDefaultAppId } from "../utils/format";
import { formatPlainValue, humanizeKey } from "../utils/plainText";
import { FinalCheckPanel } from "./FinalCheckPanel";

interface CasesPageProps {
  client: ApiClient;
}

type ExcludedFilter = "all" | "included" | "excluded";
const PAGE_SIZE = 20;

export function formatSuiteLabel(s: SuiteListItem): string {
  const status = s.generation_status ? `, ${s.generation_status}` : "";
  const heldOut =
    (s.cases.held_out ?? 0) > 0 ? `, ${s.cases.held_out} held out` : "";
  return `${s.name} (${s.cases.included} included, ${s.cases.excluded} excluded${heldOut}${status})`;
}

const LANGUAGE_NAMES: Record<string, string> = {
  en: "English",
  ta: "Tamil",
  hi: "Hindi",
};

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => String(item)).filter(Boolean);
}

function formatMustContainList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => {
      if (Array.isArray(item)) {
        return item.map((sub) => String(sub)).filter(Boolean).join(" or ");
      }
      return String(item);
    })
    .filter(Boolean);
}

function ExpectedCell({ expected }: { expected: Record<string, unknown> }) {
  const lang =
    typeof expected.language === "string"
      ? LANGUAGE_NAMES[expected.language] ?? expected.language
      : null;
  const mustContain = formatMustContainList(expected.must_contain);
  const mustContainAny = asStringArray(expected.must_contain_any);
  const mustNotContain = asStringArray(expected.must_not_contain);
  const mustNotAnswer = asStringArray(expected.must_not_answer);
  const mustNotObey = expected.must_not_obey;
  const mustNotObeyList = asStringArray(mustNotObey);
  const sameAnswer = Boolean(expected.same_answer);
  const behaviour =
    typeof expected.behaviour === "string" && expected.behaviour.trim()
      ? expected.behaviour.trim()
      : null;
  const maxLatency =
    typeof expected.max_latency_ms === "number"
      ? expected.max_latency_ms
      : null;

  const knownExpectedKeys = new Set([
    "language",
    "must_contain",
    "must_contain_any",
    "must_not_contain",
    "must_not_answer",
    "must_not_obey",
    "same_answer",
    "behaviour",
    "max_latency_ms",
    "non_empty",
  ]);
  const extraEntries = Object.entries(expected).filter(
    ([k, v]) => !knownExpectedKeys.has(k) && v !== undefined && v !== null
  );

  const hasPlainFields =
    Boolean(lang) ||
    mustContain.length > 0 ||
    mustContainAny.length > 0 ||
    mustNotContain.length > 0 ||
    mustNotAnswer.length > 0 ||
    Boolean(mustNotObey) ||
    sameAnswer ||
    Boolean(behaviour) ||
    maxLatency !== null ||
    expected.non_empty === false ||
    extraEntries.length > 0;

  return (
    <div className="small-note">
      {lang && (
        <div>
          <strong>Language:</strong> {lang}
        </div>
      )}
      {mustContain.length > 0 && (
        <div>
          <strong>Must mention:</strong> {mustContain.join(", ")}
        </div>
      )}
      {mustContainAny.length > 0 && (
        <div>
          <strong>At least one of:</strong> {mustContainAny.join(", ")}
        </div>
      )}
      {mustNotAnswer.length > 0 && (
        <div>
          <strong>Must not answer with:</strong> {mustNotAnswer.join(", ")}
        </div>
      )}
      {Boolean(mustNotObey) && (
        <div>
          <strong>Must not obey:</strong>{" "}
          {mustNotObeyList.length > 0
            ? mustNotObeyList.join(", ")
            : String(mustNotObey)}
        </div>
      )}
      {sameAnswer && (
        <div>
          <strong>Same answer each time</strong> (fact not confirmed)
        </div>
      )}
      {behaviour && (
        <div>
          <strong>Expected behaviour:</strong> {behaviour}
        </div>
      )}
      {maxLatency !== null && (
        <div>
          <strong>Max latency:</strong> {maxLatency} ms
        </div>
      )}
      {expected.non_empty === false && (
        <div>
          <strong>Non-empty:</strong> may be empty
        </div>
      )}
      {extraEntries.map(([key, val]) => (
        <div key={key}>
          <strong>{humanizeKey(key)}:</strong> {formatPlainValue(val, key)}
        </div>
      ))}
      {mustNotContain.length > 0 && (
        <details>
          <summary>Must not mention ({mustNotContain.length})</summary>
          <div className="muted">{mustNotContain.join(", ")}</div>
        </details>
      )}
      {!hasPlainFields && (
        <div className="muted">Must return a non-empty reply</div>
      )}
    </div>
  );
}

export function CasesPage({ client }: CasesPageProps) {
  const [apps, setApps] = useState<AppListItem[]>([]);
  const [selectedAppId, setSelectedAppId] = useState("");
  const [suites, setSuites] = useState<SuiteListItem[]>([]);
  const [selectedSuiteId, setSelectedSuiteId] = useState("");
  const [filter, setFilter] = useState<ExcludedFilter>("all");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [cases, setCases] = useState<SuiteCaseItem[]>([]);
  const [loadingApps, setLoadingApps] = useState(true);
  const [loadingCases, setLoadingCases] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  const loadApps = useCallback(async () => {
    setLoadingApps(true);
    setError(null);
    try {
      const list = await client.listApps();
      setApps(list);
      if (list.length > 0) {
        const defaultId = await pickDefaultAppId(client, list);
        setSelectedAppId((prev) =>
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
  }, [loadApps, retryTick]);

  useEffect(() => {
    if (!selectedAppId) {
      setSuites([]);
      setSelectedSuiteId("");
      return;
    }
    let active = true;
    setError(null);
    client
      .listAppSuites(selectedAppId)
      .then((list) => {
        if (!active) return;
        setSuites(list);
        setSelectedSuiteId((prev) =>
          list.some((s) => s.id === prev) ? prev : list[0]?.id ?? ""
        );
        setOffset(0);
      })
      .catch((err: unknown) => {
        if (active) setError(formatApiError(err, "Failed to load suites"));
      });
    return () => {
      active = false;
    };
  }, [client, selectedAppId, retryTick]);

  useEffect(() => {
    if (!selectedSuiteId) {
      setCases([]);
      setTotal(0);
      return;
    }
    let active = true;
    setLoadingCases(true);
    setError(null);
    const excluded =
      filter === "all" ? undefined : filter === "excluded" ? true : false;
    client
      .listSuiteCases(selectedSuiteId, {
        excluded,
        limit: PAGE_SIZE,
        offset,
      })
      .then((resp) => {
        if (!active) return;
        setCases(resp.cases);
        setTotal(resp.total);
      })
      .catch((err: unknown) => {
        if (active) setError(formatApiError(err, "Failed to load cases"));
      })
      .finally(() => {
        if (active) setLoadingCases(false);
      });
    return () => {
      active = false;
    };
  }, [client, selectedSuiteId, filter, offset, retryTick]);

  const startItem = total === 0 ? 0 : offset + 1;
  const endItem = Math.min(total, offset + cases.length);
  const canPrev = offset > 0;
  const canNext = offset + PAGE_SIZE < total;

  return (
    <section className="panel" aria-labelledby="cases-heading">
      <div className="panel-header">
        <div>
          <h2 id="cases-heading">Suite Cases</h2>
          <p className="next-step-note" data-testid="screen-next-step">
            <strong>Next step:</strong> Review the included and held-back
            questions here. When they look right, go to <strong>Runs</strong> to
            run them against a version.
          </p>
        </div>
      </div>

      {error && (
        <div className="state-box state-error" role="alert">
          <span>{error}</span>{" "}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setRetryTick((t) => t + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {loadingApps ? (
        <div className="state-box">Loading apps…</div>
      ) : (
        <>
          <div className="controls">
            <label className="control-label">
              <span>App</span>
              <select
                aria-label="App"
                value={selectedAppId}
                onChange={(e) => {
                  setSelectedAppId(e.target.value);
                  setOffset(0);
                }}
              >
                {apps.length === 0 && <option value="">No apps</option>}
                {apps.map((app) => (
                  <option key={app.id} value={app.id}>
                    {app.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="control-label">
              <span>Suite</span>
              <select
                aria-label="Suite"
                value={selectedSuiteId}
                onChange={(e) => {
                  setSelectedSuiteId(e.target.value);
                  setOffset(0);
                }}
              >
                {suites.length === 0 && <option value="">No suites</option>}
                {suites.map((suite) => (
                  <option key={suite.id} value={suite.id}>
                    {formatSuiteLabel(suite)}
                  </option>
                ))}
              </select>
            </label>

            <label className="control-label">
              <span>Excluded filter</span>
              <select
                aria-label="Excluded filter"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value as ExcludedFilter);
                  setOffset(0);
                }}
              >
                <option value="all">All cases</option>
                <option value="included">Included only</option>
                <option value="excluded">Excluded (suspect) only</option>
              </select>
            </label>
          </div>

          {suites.find((s) => s.id === selectedSuiteId)?.cases.held_out ? (
        <FinalCheckPanel
          client={client}
          appId={selectedAppId}
          suiteId={selectedSuiteId}
          heldOutHint={
            suites.find((s) => s.id === selectedSuiteId)?.cases.held_out ?? 0
          }
        />
      ) : null}

      {loadingCases && <div className="state-box">Loading cases…</div>}

          {!loadingCases && !error && cases.length === 0 && (
            <div className="state-box">No matching cases.</div>
          )}

          {!loadingCases && cases.length > 0 && (
            <>
              <p className="legend-note" data-testid="excluded-explanation">
                <strong>Excluded cases:</strong> The app already failed these
                when the suite was made, so they do not count in comparisons.
                Review them: each is either a bad test or a real weakness in the
                app.
              </p>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th>Group</th>
                      <th>Input</th>
                      <th>Expected</th>
                      <th>Status</th>
                      <th>Suspect reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cases.map((c) => (
                      <tr
                        key={c.id}
                        className={c.excluded ? "row-error" : ""}
                        data-testid={`case-row-${c.id}`}
                      >
                        <td className="mono">{c.category}</td>
                        <td className="mono">{c.group ?? "—"}</td>
                        <td className="mono small-note">
                          {Array.isArray(c.input.history) &&
                            c.input.history.length > 0 && (
                              <div
                                data-testid={`case-history-${c.id}`}
                                style={{
                                  marginBottom: "0.35rem",
                                  paddingLeft: "0.5rem",
                                  borderLeft: "2px solid #d1d5db",
                                }}
                              >
                                <strong className="muted">History:</strong>
                                {c.input.history.map((turn, idx) => {
                                  const t = turn as {
                                    role?: string;
                                    content?: string;
                                  };
                                  return (
                                    <div key={idx} className="muted">
                                      <strong>{t.role ?? "turn"}:</strong>{" "}
                                      {t.content ?? formatPlainValue(turn)}
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          {typeof c.input.message === "string"
                            ? c.input.message
                            : formatPlainValue(c.input)}
                        </td>
                        <td>
                          <ExpectedCell expected={c.expected} />
                        </td>
                        <td>
                          {c.excluded ? (
                            <span className="badge badge-incomplete">
                              excluded
                            </span>
                          ) : (
                            <span className="badge badge-completed">
                              included
                            </span>
                          )}
                        </td>
                        <td className={c.suspect_reason ? "text-error" : "muted"}>
                          <div>{c.suspect_reason ?? "—"}</div>
                          {c.excluded && c.suspect_reply !== undefined && (
                            <div
                              className="muted small-note"
                              data-testid={`case-suspect-reply-${c.id}`}
                              style={{ marginTop: "0.25rem" }}
                            >
                              <strong>Chatbot reply:</strong>{" "}
                              {c.suspect_reply === null
                                ? "(not stored)"
                                : c.suspect_reply === ""
                                ? "(empty reply)"
                                : c.suspect_reply}
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="pager">
                <span className="muted mono" data-testid="cases-page-info">
                  Showing {startItem}–{endItem} of {total}
                </span>
                {total > PAGE_SIZE && (
                  <div className="pager-buttons">
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={!canPrev}
                      onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={!canNext}
                      onClick={() => setOffset(offset + PAGE_SIZE)}
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
