const KNOWN_LABELS: Record<string, string> = {
  retrieved_chunks: "Documents the bot looked up",
  latency_ms: "Reply time",
  language: "Language",
  detected_script: "Script detected",
  tool_calls: "Tools the bot called",
  usage: "Token usage",
  input_tokens: "Input tokens",
  output_tokens: "Output tokens",
  key_header: "Key header",
  key_prefix: "Key prefix",
  headers: "Extra headers",
  body: "Body template",
  request: "Request fields",
  response: "Response fields",
  reply: "Reply field",
  debug: "Debug field",
  sources: "Sources field",
  max_parallel: "Max parallel messages",
  requests_per_minute: "Requests per minute",
  timeout_s: "Timeout (seconds)",
  stream_path: "Stream text field",
  stream_end: "Stream end",
  daily_limit: "Daily limit",
  min_effect: "Minimum change to block",
  confidence: "Confidence level",
  max_drop: "Max allowed drop",
  min_cases: "Minimum cases",
  on_error: "On errors",
  on_incomplete: "On incomplete run",
  on_inconclusive: "On inconclusive result",
  on_broken_fact: "On broken fact",
  on_broken_language: "On broken language",
  on_forbidden_phrase: "On forbidden phrase",
  on_built_in_phrase: "On built-in phrase",
  on_broken_action: "On broken action",
  on_app_error: "On application error",
  on_flaky_drop: "On flaky questions getting worse",
  min_flaky_drop: "Minimum flaky drop",
  max_flaky_chance: "Max flaky chance",
  on_lost_question: "On lost question",
  min_lost_repeats: "Minimum repeats to block a lost question",
  max_small_fall: "Largest allowed fall in a small check",
  lost_questions: "Questions that went from always right to always wrong",
  unanswered_check: "The new version got no reply for a check",
  untested: "Checks that could not be tested",
  metrics: "Gated checks",
  judge: "Judge",
  judge_model: "Judge model",
  rule_version: "Rule version",
  repeats: "Repeats per question",
  seed: "Seed",
  temperature: "Temperature",
  model: "Model",
  prompt_version: "Prompt version",
  dataset_version: "Dataset version",
  message: "Question",
  history: "History",
  must_contain: "Must mention",
  must_contain_any: "At least one of",
  must_not_contain: "Must not mention",
  behaviour: "Expected behaviour",
  non_empty: "Non-empty reply",
  max_latency_ms: "Max reply time",
};

export function humanizeKey(key: string): string {
  if (KNOWN_LABELS[key]) return KNOWN_LABELS[key];
  const spaced = key.replace(/[_-]+/g, " ").trim();
  if (!spaced) return key;
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function formatPlainValue(value: unknown, key?: string): string {
  if (value === null || value === undefined) return "not set";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") {
    if (key === "latency_ms" || key === "max_latency_ms") return `${value} ms`;
    if (key === "timeout_s") return `${value} s`;
    return String(value);
  }
  if (typeof value === "string") return value || "empty";
  if (Array.isArray(value)) {
    if (value.length === 0) return "none";
    return value
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const obj = item as Record<string, unknown>;
          if (typeof obj.text === "string") {
            const prefix = obj.id ? `${String(obj.id)}: ` : "";
            const score =
              typeof obj.score === "number" ? ` (score ${obj.score.toFixed(2)})` : "";
            return `${prefix}${obj.text}${score}`;
          }
          return Object.entries(obj)
            .map(([k, v]) => `${humanizeKey(k)}: ${formatPlainValue(v, k)}`)
            .join(", ");
        }
        return formatPlainValue(item);
      })
      .join("; ");
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return "none";
    return entries
      .map(([k, v]) => `${humanizeKey(k)}: ${formatPlainValue(v, k)}`)
      .join(", ");
  }
  return String(value);
}

export function toLabelValuePairs(
  obj: Record<string, unknown>
): Array<{ key: string; label: string; value: string }> {
  return Object.entries(obj).map(([key, val]) => ({
    key,
    label: humanizeKey(key),
    value: formatPlainValue(val, key),
  }));
}
