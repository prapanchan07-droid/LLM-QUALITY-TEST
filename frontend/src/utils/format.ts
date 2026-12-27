import {
  ApiClient,
  AppListItem,
  Run,
  SuiteCaseItem,
  SuiteListItem,
} from "../api";

export function shortId(id: string | null | undefined): string {
  if (!id) return "—";
  return id.length > 8 ? id.slice(0, 8) : id;
}

export function formatLocalTime(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZoneName: "short",
  });
}

export function formatRunOptionLabel(r: Run): string {
  const parts = [r.app_name, r.version_label, r.suite_name].filter(
    (p): p is string => Boolean(p && p.trim())
  );
  const idPart = shortId(r.id);
  const label = parts.length > 0 ? `${parts.join(" • ")} (${idPart})` : idPart;
  return `${label} — ${r.status}, ${r.counts.results} results`;
}

export function formatNameWithId(
  name: string | null | undefined,
  id: string | null | undefined
): string {
  const sid = shortId(id);
  if (name && name.trim()) return `${name.trim()} (${sid})`;
  return sid;
}

export function formatRunPairHeading(item: {
  id: string;
  app_name?: string | null;
  suite_name?: string | null;
  baseline_label?: string | null;
  candidate_label?: string | null;
  baseline_run_id: string;
  candidate_run_id: string;
}): string {
  const parts: string[] = [];
  if (item.app_name) parts.push(item.app_name);
  if (item.suite_name) parts.push(item.suite_name);
  if (parts.length > 0) {
    return `${parts.join(" • ")} (${shortId(item.id)})`;
  }
  return shortId(item.id);
}

export function extractCaseQuestion(c: SuiteCaseItem): string {
  const input = c.input ?? {};
  const msg =
    typeof input.message === "string"
      ? input.message
      : typeof input.question === "string"
      ? input.question
      : typeof input.prompt === "string"
      ? input.prompt
      : "";
  return msg.trim();
}

export async function loadSuiteQuestionsMap(
  client: ApiClient,
  suiteId: string
): Promise<Record<string, string>> {
  const map: Record<string, string> = {};
  let offset = 0;
  const limit = 200;
  for (let page = 0; page < 10; page += 1) {
    const resp = await client.listSuiteCases(suiteId, { limit, offset });
    for (const c of resp.cases) {
      const q = extractCaseQuestion(c);
      if (q) map[c.id] = q;
    }
    offset += resp.cases.length;
    if (offset >= resp.total || resp.cases.length === 0) break;
  }
  return map;
}

export function isReadySuiteWithCases(suite: SuiteListItem): boolean {
  const finished =
    suite.generation_status === "done" || suite.generation_status === null;
  return finished && suite.cases.included > 0;
}

export async function pickDefaultAppId(
  client: ApiClient,
  apps: AppListItem[]
): Promise<string> {
  if (apps.length === 0) return "";
  if (apps.length === 1) return apps[0].id;
  for (const app of apps) {
    try {
      const suites = await client.listAppSuites(app.id);
      if (suites.some(isReadySuiteWithCases)) {
        return app.id;
      }
    } catch {
      // Ignore individual app lookup failures and try the next app.
    }
  }
  return apps[0].id;
}

export function pickComparablePair(runs: Run[]): {
  baselineId: string;
  candidateId: string;
} {
  if (runs.length === 0) return { baselineId: "", candidateId: "" };
  const bySuite = new Map<string, Run[]>();
  for (const r of runs) {
    const list = bySuite.get(r.suite_id) ?? [];
    list.push(r);
    bySuite.set(r.suite_id, list);
  }
  for (const list of bySuite.values()) {
    // Runs are ordered newest first: pick the newest finished run as candidate
    // and the run before it on the same suite as baseline.
    const finished = list.filter(
      (r) => r.status === "completed" || r.status === "failed"
    );
    const pool = finished.length >= 2 ? finished : list;
    if (pool.length >= 2) {
      return { baselineId: pool[1].id, candidateId: pool[0].id };
    }
  }
  return { baselineId: runs[0].id, candidateId: runs[0].id };
}
