/**
 * Lightweight parser for agent pack files (JSON or the YAML subset used by
 * scripts/packs/agent_bot.yaml). Avoids adding a heavy YAML dependency to the
 * frontend bundle.
 */

function stripComment(line: string): string {
  let inSingle = false;
  let inDouble = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === "'" && !inDouble) inSingle = !inSingle;
    else if (ch === '"' && !inSingle) inDouble = !inDouble;
    else if (ch === "#" && !inSingle && !inDouble) {
      if (i === 0 || /\s/.test(line[i - 1])) {
        return line.slice(0, i);
      }
    }
  }
  return line;
}

function splitTopLevel(text: string, delimiter = ","): string[] {
  const parts: string[] = [];
  let current = "";
  let depthBracket = 0;
  let depthBrace = 0;
  let inSingle = false;
  let inDouble = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "'" && !inDouble) {
      inSingle = !inSingle;
      current += ch;
    } else if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
      current += ch;
    } else if (!inSingle && !inDouble) {
      if (ch === "[") depthBracket += 1;
      else if (ch === "]") depthBracket -= 1;
      else if (ch === "{") depthBrace += 1;
      else if (ch === "}") depthBrace -= 1;
      else if (ch === delimiter && depthBracket === 0 && depthBrace === 0) {
        parts.push(current);
        current = "";
        continue;
      }
      current += ch;
    } else {
      current += ch;
    }
  }
  if (current.trim() !== "") {
    parts.push(current);
  }
  return parts;
}

function parseScalar(raw: string): unknown {
  const s = raw.trim();
  if (s === "") return "";
  if (s === "true") return true;
  if (s === "false") return false;
  if (s === "null" || s === "~") return null;
  if (
    (s.startsWith('"') && s.endsWith('"')) ||
    (s.startsWith("'") && s.endsWith("'"))
  ) {
    return s.slice(1, -1);
  }
  if (/^-?\d+(\.\d+)?$/.test(s)) {
    return Number(s);
  }
  if (s.startsWith("[") && s.endsWith("]")) {
    const inner = s.slice(1, -1).trim();
    if (!inner) return [];
    return splitTopLevel(inner).map((item) => parseScalar(item));
  }
  if (s.startsWith("{") && s.endsWith("}")) {
    const inner = s.slice(1, -1).trim();
    const obj: Record<string, unknown> = {};
    if (!inner) return obj;
    for (const pair of splitTopLevel(inner)) {
      const colonIdx = findKeyValueColon(pair);
      if (colonIdx === -1) {
        throw new Error(`Invalid flow mapping entry: "${pair.trim()}"`);
      }
      const key = String(parseScalar(pair.slice(0, colonIdx)));
      const val = parseScalar(pair.slice(colonIdx + 1));
      obj[key] = val;
    }
    return obj;
  }
  return s;
}

function findKeyValueColon(text: string): number {
  let inSingle = false;
  let inDouble = false;
  let depthBracket = 0;
  let depthBrace = 0;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "'" && !inDouble) inSingle = !inSingle;
    else if (ch === '"' && !inSingle) inDouble = !inDouble;
    else if (!inSingle && !inDouble) {
      if (ch === "[") depthBracket += 1;
      else if (ch === "]") depthBracket -= 1;
      else if (ch === "{") depthBrace += 1;
      else if (ch === "}") depthBrace -= 1;
      else if (ch === ":" && depthBracket === 0 && depthBrace === 0) {
        if (i === text.length - 1 || /\s/.test(text[i + 1])) {
          return i;
        }
      }
    }
  }
  return -1;
}

function parseSimpleYamlPack(text: string): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  const lines = text.replace(/\r\n/g, "\n").split("\n");

  let inCases = false;
  const cases: Record<string, unknown>[] = [];
  let currentCase: Record<string, unknown> | null = null;
  let currentListKey: string | null = null;

  for (let i = 0; i < lines.length; i += 1) {
    const cleaned = stripComment(lines[i]).trimEnd();
    if (cleaned.trim() === "") continue;

    const indent = cleaned.length - cleaned.trimStart().length;
    const content = cleaned.trim();

    if (indent === 0) {
      currentCase = null;
      currentListKey = null;
      const colonIdx = findKeyValueColon(content);
      if (colonIdx === -1) {
        throw new Error(`Cannot parse line ${i + 1}: "${content}"`);
      }
      const key = content.slice(0, colonIdx).trim();
      const rest = content.slice(colonIdx + 1).trim();
      if (key === "cases" && rest === "") {
        inCases = true;
        result.cases = cases;
      } else {
        inCases = false;
        result[key] = rest === "" ? [] : parseScalar(rest);
      }
      continue;
    }

    if (inCases) {
      if (content.startsWith("- ")) {
        const afterDash = content.slice(2).trim();
        if (currentListKey && currentCase && indent >= 4 && findKeyValueColon(afterDash) === -1) {
          const list = currentCase[currentListKey] as unknown[];
          list.push(parseScalar(afterDash));
          continue;
        }
        currentCase = {};
        cases.push(currentCase);
        currentListKey = null;
        if (afterDash !== "") {
          const colonIdx = findKeyValueColon(afterDash);
          if (colonIdx === -1) {
            throw new Error(`Cannot parse case line ${i + 1}: "${content}"`);
          }
          const key = afterDash.slice(0, colonIdx).trim();
          const rest = afterDash.slice(colonIdx + 1).trim();
          if (rest === "") {
            currentCase[key] = [];
            currentListKey = key;
          } else {
            currentCase[key] = parseScalar(rest);
          }
        }
      } else if (currentCase) {
        const colonIdx = findKeyValueColon(content);
        if (colonIdx === -1) {
          throw new Error(`Cannot parse case line ${i + 1}: "${content}"`);
        }
        const key = content.slice(0, colonIdx).trim();
        const rest = content.slice(colonIdx + 1).trim();
        if (rest === "") {
          currentCase[key] = [];
          currentListKey = key;
        } else {
          currentCase[key] = parseScalar(rest);
          currentListKey = null;
        }
      }
    } else if (content.startsWith("- ")) {
      const lastKey = Object.keys(result).pop();
      if (lastKey && Array.isArray(result[lastKey])) {
        (result[lastKey] as unknown[]).push(parseScalar(content.slice(2)));
      }
    }
  }

  return result;
}

export function parseAgentPackText(text: string): Record<string, unknown> {
  const trimmed = text.trim();
  if (!trimmed) {
    throw new Error("Paste or upload an agent pack file (YAML or JSON).");
  }
  if (trimmed.startsWith("{")) {
    const parsed = JSON.parse(trimmed);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("Agent pack JSON must be an object.");
    }
    return parsed as Record<string, unknown>;
  }
  return parseSimpleYamlPack(trimmed);
}
