import { ChangeEvent, FormEvent, useState } from "react";
import { ApiClient, SuiteListItem, formatApiError } from "../api";

interface ImportRecordingPanelProps {
  client: ApiClient;
  appId: string;
  suites: SuiteListItem[];
  onImported: () => Promise<void> | void;
}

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

export function ImportRecordingPanel({
  client,
  appId,
  suites,
  onImported,
}: ImportRecordingPanelProps) {
  const [file, setFile] = useState<File | null>(null);
  const [versionLabel, setVersionLabel] = useState("");
  const [targetMode, setTargetMode] = useState<"new" | "existing">("new");
  const [suiteName, setSuiteName] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    run_id: string;
    results: number;
    warnings: string[];
  } | null>(null);

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const next = e.target.files?.[0] ?? null;
    setFile(next);
    setError(null);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    if (!appId) {
      setError("Select an app first.");
      return;
    }
    if (!file) {
      setError("Choose a CSV, JSON, or JSONL file to import.");
      return;
    }
    const label = versionLabel.trim();
    if (!label) {
      setError("Enter a version label for these recorded answers.");
      return;
    }
    if (targetMode === "new" && !suiteName.trim()) {
      setError("Enter a new suite name.");
      return;
    }
    if (targetMode === "existing" && !suiteId) {
      setError("Select an existing suite.");
      return;
    }

    setWorking(true);
    try {
      const contentBase64 = await fileToBase64(file);
      const resp = await client.importRecording(appId, {
        filename: file.name,
        content_base64: contentBase64,
        version_label: label,
        ...(targetMode === "new"
          ? { suite_name: suiteName.trim() }
          : { suite_id: suiteId }),
      });
      setResult({
        run_id: resp.run_id,
        results: resp.results,
        warnings: resp.warnings ?? [],
      });
      await onImported();
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to import recorded answers"));
    } finally {
      setWorking(false);
    }
  }

  return (
    <div
      className="summary-card"
      data-testid="import-recording-panel"
      style={{ marginBottom: "0.9rem" }}
    >
      <h3 style={{ marginTop: 0 }}>Import recorded answers</h3>
      <p className="muted small-note" style={{ marginTop: 0 }}>
        Upload a CSV, JSON, or JSONL file of replies already collected from the
        chatbot. The chatbot is never called.{" "}
        <strong>Do not import personal data.</strong>
      </p>
      <form className="gen-form" onSubmit={handleSubmit}>
        <div className="gen-grid">
          <label className="control-label">
            <span>Recording file (.csv, .json, .jsonl)</span>
            <input
              type="file"
              aria-label="Recording file"
              accept=".csv,.json,.jsonl"
              onChange={handleFileChange}
            />
          </label>
          <label className="control-label">
            <span>Version label</span>
            <input
              type="text"
              aria-label="Import version label"
              placeholder="e.g. july-log"
              value={versionLabel}
              onChange={(e) => setVersionLabel(e.target.value)}
            />
          </label>
          <label className="control-label">
            <span>Suite target</span>
            <select
              aria-label="Import suite target"
              value={targetMode}
              onChange={(e) =>
                setTargetMode(e.target.value as "new" | "existing")
              }
            >
              <option value="new">New suite</option>
              <option value="existing">Existing suite</option>
            </select>
          </label>
          {targetMode === "new" ? (
            <label className="control-label">
              <span>New suite name</span>
              <input
                type="text"
                aria-label="Import suite name"
                placeholder="From the July log"
                value={suiteName}
                onChange={(e) => setSuiteName(e.target.value)}
              />
            </label>
          ) : (
            <label className="control-label">
              <span>Existing suite</span>
              <select
                aria-label="Import existing suite"
                value={suiteId}
                onChange={(e) => setSuiteId(e.target.value)}
              >
                <option value="">Choose a suite</option>
                {suites.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        <div>
          <button
            type="submit"
            className="btn-primary"
            disabled={working || !appId}
          >
            {working ? "Importing…" : "Import answers"}
          </button>
        </div>
      </form>

      {error && (
        <div
          className="state-box state-error"
          role="alert"
          style={{ marginTop: "0.6rem" }}
        >
          {error}
        </div>
      )}

      {result && (
        <div
          className="state-box state-info"
          role="status"
          data-testid="import-recording-result"
          style={{ marginTop: "0.6rem", textAlign: "left" }}
        >
          Imported <strong>{result.results}</strong> recorded answer(s) as run{" "}
          <span className="mono">{result.run_id}</span>.
          {result.warnings.length > 0 && (
            <ul
              className="flaky-list"
              data-testid="import-recording-warnings"
              style={{ marginTop: "0.35rem" }}
            >
              {result.warnings.map((w, idx) => (
                <li key={`${idx}-${w}`}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
