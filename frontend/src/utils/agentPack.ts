import { parse as parseYaml } from "yaml";

/**
 * Parses an agent pack file (YAML or JSON) using the maintained `yaml`
 * package so block style, flow style, multi-line strings, comments, and
 * nested structures are handled accurately.
 */
export function parseAgentPackText(text: string): Record<string, unknown> {
  const trimmed = text.trim();
  if (!trimmed) {
    throw new Error("Paste or upload an agent pack file (YAML or JSON).");
  }

  let parsed: unknown;
  if (trimmed.startsWith("{")) {
    try {
      parsed = JSON.parse(trimmed);
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : String(err);
      throw new Error(`Invalid JSON in agent pack: ${detail}`);
    }
  } else {
    try {
      parsed = parseYaml(trimmed);
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : String(err);
      throw new Error(`Invalid YAML in agent pack: ${detail}`);
    }
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Agent pack must be a YAML or JSON object.");
  }

  return parsed as Record<string, unknown>;
}
