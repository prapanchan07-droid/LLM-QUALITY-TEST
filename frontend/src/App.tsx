import { useMemo, useState } from "react";
import {
  ApiClient,
  createApiClient,
  isMockMode,
  loadAdminKey,
  saveAdminKey,
} from "./api";
import { AppsPage } from "./components/AppsPage";
import { CasesPage } from "./components/CasesPage";
import { ComparePage } from "./components/ComparePage";
import { GatePage } from "./components/GatePage";
import { GenerateSuitePage } from "./components/GenerateSuitePage";
import { ProfilePage } from "./components/ProfilePage";
import { ReportPage } from "./components/ReportPage";
import { RunDetailPage } from "./components/RunDetailPage";
import { RunsPage } from "./components/RunsPage";

interface AppProps {
  client?: ApiClient;
  mockMode?: boolean;
}

type View =
  | { name: "runs" }
  | { name: "detail"; runId: string }
  | { name: "report"; runId: string }
  | { name: "apps" }
  | { name: "cases" }
  | { name: "compare" }
  | { name: "gate" }
  | { name: "profile" }
  | { name: "generate" };

export function App({ client, mockMode }: AppProps) {
  const usingMock = mockMode ?? isMockMode();
  const [adminKey, setAdminKey] = useState(() =>
    usingMock ? "" : loadAdminKey()
  );
  const [refreshTick, setRefreshTick] = useState(0);
  const apiClient = useMemo(
    () => client ?? createApiClient(() => adminKey),
    [client, adminKey]
  );
  const [view, setView] = useState<View>({ name: "runs" });

  function handleAdminKeyChange(value: string) {
    setAdminKey(value);
    saveAdminKey(value);
    setRefreshTick((t) => t + 1);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <h1>LLM Quality Engineering</h1>
            {usingMock && <span className="pill-mock">Mock mode</span>}
          </div>
          <div className="topbar-right">
            {!usingMock && (
              <label className="admin-key-field">
                <span>Admin key</span>
                <input
                  type="password"
                  aria-label="Admin key"
                  placeholder="Bearer key"
                  autoComplete="off"
                  value={adminKey}
                  onChange={(e) => handleAdminKeyChange(e.target.value)}
                />
              </label>
            )}
            <nav aria-label="Primary navigation" className="nav">
              <button
                type="button"
                className={
                  view.name === "runs" ||
                  view.name === "detail" ||
                  view.name === "report"
                    ? "nav-btn active"
                    : "nav-btn"
                }
                onClick={() => setView({ name: "runs" })}
              >
                Runs
              </button>
              <button
                type="button"
                className={view.name === "compare" ? "nav-btn active" : "nav-btn"}
                onClick={() => setView({ name: "compare" })}
              >
                Compare
              </button>
              <button
                type="button"
                className={view.name === "gate" ? "nav-btn active" : "nav-btn"}
                onClick={() => setView({ name: "gate" })}
              >
                Gate
              </button>
              <button
                type="button"
                className={
                  view.name === "profile" ? "nav-btn active" : "nav-btn"
                }
                onClick={() => setView({ name: "profile" })}
              >
                Profile
              </button>
              <button
                type="button"
                className={
                  view.name === "generate" ? "nav-btn active" : "nav-btn"
                }
                onClick={() => setView({ name: "generate" })}
              >
                Generate suite
              </button>
              <button
                type="button"
                className={view.name === "cases" ? "nav-btn active" : "nav-btn"}
                onClick={() => setView({ name: "cases" })}
              >
                Cases
              </button>
              <button
                type="button"
                className={view.name === "apps" ? "nav-btn active" : "nav-btn"}
                onClick={() => setView({ name: "apps" })}
              >
                Apps
              </button>
            </nav>
          </div>
        </div>
      </header>

      <main className="main">
        {view.name === "runs" && (
          <RunsPage
            key={`runs-${refreshTick}`}
            client={apiClient}
            onSelectRun={(runId) => setView({ name: "detail", runId })}
          />
        )}
        {view.name === "detail" && (
          <RunDetailPage
            key={`detail-${view.runId}-${refreshTick}`}
            client={apiClient}
            runId={view.runId}
            onBack={() => setView({ name: "runs" })}
            onOpenReport={() =>
              setView({ name: "report", runId: view.runId })
            }
          />
        )}
        {view.name === "report" && (
          <ReportPage
            key={`report-${view.runId}-${refreshTick}`}
            client={apiClient}
            runId={view.runId}
            onBack={() => setView({ name: "detail", runId: view.runId })}
          />
        )}
        {view.name === "compare" && (
          <ComparePage key={`compare-${refreshTick}`} client={apiClient} />
        )}
        {view.name === "gate" && (
          <GatePage key={`gate-${refreshTick}`} client={apiClient} />
        )}
        {view.name === "profile" && (
          <ProfilePage
            key={`profile-${refreshTick}`}
            client={apiClient}
            onGoToGenerate={() => setView({ name: "generate" })}
          />
        )}
        {view.name === "generate" && (
          <GenerateSuitePage
            key={`generate-${refreshTick}`}
            client={apiClient}
            mockMode={usingMock}
          />
        )}
        {view.name === "cases" && (
          <CasesPage key={`cases-${refreshTick}`} client={apiClient} />
        )}
        {view.name === "apps" && (
          <AppsPage key={`apps-${refreshTick}`} client={apiClient} />
        )}
      </main>
    </div>
  );
}

export default App;
