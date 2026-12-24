import { useMemo, useState } from "react";
import { ApiClient, createApiClient, isMockMode } from "./api";
import { ComparePage } from "./components/ComparePage";
import { RunDetailPage } from "./components/RunDetailPage";
import { RunsPage } from "./components/RunsPage";

interface AppProps {
  client?: ApiClient;
  mockMode?: boolean;
}

type View =
  | { name: "runs" }
  | { name: "detail"; runId: string }
  | { name: "compare" };

export function App({ client, mockMode }: AppProps) {
  const apiClient = useMemo(() => client ?? createApiClient(), [client]);
  const usingMock = mockMode ?? isMockMode();
  const [view, setView] = useState<View>({ name: "runs" });

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <h1>LLM Quality Engineering</h1>
            {usingMock && <span className="pill-mock">Mock mode</span>}
          </div>
          <nav aria-label="Primary navigation" className="nav">
            <button
              type="button"
              className={view.name === "runs" || view.name === "detail" ? "nav-btn active" : "nav-btn"}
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
          </nav>
        </div>
      </header>

      <main className="main">
        {view.name === "runs" && (
          <RunsPage
            client={apiClient}
            onSelectRun={(runId) => setView({ name: "detail", runId })}
          />
        )}
        {view.name === "detail" && (
          <RunDetailPage
            client={apiClient}
            runId={view.runId}
            onBack={() => setView({ name: "runs" })}
          />
        )}
        {view.name === "compare" && <ComparePage client={apiClient} />}
      </main>
    </div>
  );
}

export default App;
