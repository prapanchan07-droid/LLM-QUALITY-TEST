import { useEffect, useMemo, useState } from "react";
import { SupabaseClient } from "@supabase/supabase-js";
import {
  ApiClient,
  ApiError,
  MeResponse,
  createApiClient,
  isMockMode,
  loadAdminKey,
  saveAdminKey,
} from "./api";
import { getSupabaseClient, urlHasInviteOrRecovery } from "./auth/supabase";
import { AppsPage } from "./components/AppsPage";
import { AuthScreen } from "./components/AuthScreen";
import { CasesPage } from "./components/CasesPage";
import { ComparePage } from "./components/ComparePage";
import { GatePage } from "./components/GatePage";
import { GenerateSuitePage } from "./components/GenerateSuitePage";
import { ProfilePage } from "./components/ProfilePage";
import { RepoAnalysisPage } from "./components/RepoAnalysisPage";
import { ReportPage } from "./components/ReportPage";
import { RunDetailPage } from "./components/RunDetailPage";
import { RunsPage } from "./components/RunsPage";

interface AppProps {
  client?: ApiClient;
  mockMode?: boolean;
  supabaseClient?: SupabaseClient | null;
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
  | { name: "generate" }
  | { name: "repo" };

export function App({ client, mockMode, supabaseClient }: AppProps) {
  const usingMock = mockMode ?? isMockMode();
  const supabase = useMemo(
    () =>
      supabaseClient !== undefined
        ? supabaseClient
        : usingMock
          ? null
          : getSupabaseClient(),
    [supabaseClient, usingMock]
  );

  const [adminKey, setAdminKey] = useState(() =>
    usingMock ? "" : loadAdminKey()
  );
  const [accessToken, setAccessToken] = useState<string>("");
  const [authReady, setAuthReady] = useState(!supabase);
  const [needsPasswordSetup, setNeedsPasswordSetup] = useState(() =>
    usingMock ? false : urlHasInviteOrRecovery()
  );
  const [me, setMe] = useState<MeResponse | null>(
    usingMock ? { user_id: null, operator: true, sign_in: false } : null
  );
  const [authReason, setAuthReason] = useState<string | null>(null);
  const [checkingMe, setCheckingMe] = useState(!usingMock);
  const [refreshTick, setRefreshTick] = useState(0);
  const [view, setView] = useState<View>({ name: "runs" });
  const [visitedTabs, setVisitedTabs] = useState<string[]>([]);

  useEffect(() => {
    if (
      view.name === "profile" ||
      view.name === "generate" ||
      view.name === "repo"
    ) {
      setVisitedTabs((prev) =>
        prev.includes(view.name) ? prev : [...prev, view.name]
      );
    }
  }, [view.name]);

  // Track Supabase session and keep the access token refreshed (sessionStorage only).
  useEffect(() => {
    if (!supabase) {
      setAuthReady(true);
      return;
    }
    let active = true;
    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return;
        setAccessToken(data.session?.access_token ?? "");
        setAuthReady(true);
      })
      .catch(() => {
        if (!active) return;
        setAccessToken("");
        setAuthReady(true);
      });

    const { data: listener } = supabase.auth.onAuthStateChange(
      (event, session) => {
        if (!active) return;
        if (event === "PASSWORD_RECOVERY") {
          setNeedsPasswordSetup(true);
        }
        if (event === "SIGNED_OUT") {
          setAccessToken("");
          setMe(null);
          setView({ name: "runs" });
          setRefreshTick((t) => t + 1);
          return;
        }
        setAccessToken(session?.access_token ?? "");
      }
    );

    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, [supabase]);

  const apiClient = useMemo(() => {
    if (client) return client;
    return createApiClient(() => accessToken || adminKey);
  }, [client, accessToken, adminKey]);

  // Call GET /me on load and whenever token/admin key changes.
  useEffect(() => {
    if (usingMock) {
      setMe({ user_id: null, operator: true, sign_in: false });
      setAuthReason(null);
      setCheckingMe(false);
      return;
    }
    if (!authReady) return;
    if (typeof apiClient.getMe !== "function") {
      setMe({ user_id: null, operator: true, sign_in: false });
      setAuthReason(null);
      setCheckingMe(false);
      return;
    }
    let active = true;
    setCheckingMe(true);
    apiClient
      .getMe()
      .then((info) => {
        if (!active) return;
        setMe(info);
        setAuthReason(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          setMe(null);
          setAuthReason(err.message || "Authentication required");
        } else {
          // Non-401 (e.g. network error or older API without /me): keep app usable.
          setMe({ user_id: null, operator: true, sign_in: false });
          setAuthReason(null);
        }
      })
      .finally(() => {
        if (active) setCheckingMe(false);
      });
    return () => {
      active = false;
    };
  }, [usingMock, authReady, apiClient, refreshTick]);

  function handleAdminKeyChange(value: string) {
    // A session token is sent instead of the key, so a key that is typed ends the
    // session here. Otherwise a token that the API refuses could not be replaced.
    if (value && accessToken) {
      setAccessToken("");
      void supabase?.auth.signOut({ scope: "local" }).catch(() => {});
    }
    setAdminKey(value);
    saveAdminKey(value);
    setRefreshTick((t) => t + 1);
  }

  async function handleSignOut() {
    if (supabase) {
      try {
        // It does not throw: offline or on a server error it keeps the session
        // and says so. Then at least this browser is signed out.
        const result = await supabase.auth.signOut();
        if (result?.error) await supabase.auth.signOut({ scope: "local" });
      } catch {
        // Clear local state regardless.
      }
    }
    setAccessToken("");
    setAdminKey("");
    saveAdminKey("");
    setMe(null);
    setAuthReason("You have been signed out.");
    setNeedsPasswordSetup(false);
    setVisitedTabs([]);
    setView({ name: "runs" });
    setRefreshTick((t) => t + 1);
  }

  const operator = me ? me.operator : true;
  const signInMode = Boolean(me?.sign_in);
  const showAuthScreen =
    !usingMock && (needsPasswordSetup || authReason !== null);

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <h1>LLM Quality Engineering</h1>
            {usingMock && <span className="pill-mock">Mock mode</span>}
          </div>
          <div className="topbar-right">
            {!usingMock && signInMode && me && !needsPasswordSetup && (
              <button
                type="button"
                className="btn-secondary"
                onClick={handleSignOut}
                data-testid="sign-out-button"
              >
                Sign out
              </button>
            )}
            {!usingMock && !signInMode && !showAuthScreen && (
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
            {!showAuthScreen && (
              <nav aria-label="Primary navigation" className="nav">
                <button
                  type="button"
                  aria-current={
                    view.name === "runs" ||
                    view.name === "detail" ||
                    view.name === "report"
                      ? "page"
                      : undefined
                  }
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
                  aria-current={view.name === "compare" ? "page" : undefined}
                  className={
                    view.name === "compare" ? "nav-btn active" : "nav-btn"
                  }
                  onClick={() => setView({ name: "compare" })}
                >
                  Compare
                </button>
                <button
                  type="button"
                  aria-current={view.name === "gate" ? "page" : undefined}
                  className={view.name === "gate" ? "nav-btn active" : "nav-btn"}
                  onClick={() => setView({ name: "gate" })}
                >
                  Gate
                </button>
                <button
                  type="button"
                  aria-current={view.name === "profile" ? "page" : undefined}
                  className={
                    view.name === "profile" ? "nav-btn active" : "nav-btn"
                  }
                  onClick={() => setView({ name: "profile" })}
                >
                  Profile
                </button>
                <button
                  type="button"
                  aria-current={view.name === "generate" ? "page" : undefined}
                  className={
                    view.name === "generate" ? "nav-btn active" : "nav-btn"
                  }
                  onClick={() => setView({ name: "generate" })}
                >
                  Generate suite
                </button>
                <button
                  type="button"
                  aria-current={view.name === "cases" ? "page" : undefined}
                  className={
                    view.name === "cases" ? "nav-btn active" : "nav-btn"
                  }
                  onClick={() => setView({ name: "cases" })}
                >
                  Cases
                </button>
                <button
                  type="button"
                  aria-current={view.name === "apps" ? "page" : undefined}
                  className={view.name === "apps" ? "nav-btn active" : "nav-btn"}
                  onClick={() => setView({ name: "apps" })}
                >
                  Apps
                </button>
                {operator && (
                  <button
                    type="button"
                    aria-current={view.name === "repo" ? "page" : undefined}
                    className={
                      view.name === "repo" ? "nav-btn active" : "nav-btn"
                    }
                    onClick={() => setView({ name: "repo" })}
                  >
                    Repo analysis
                  </button>
                )}
              </nav>
            )}
          </div>
        </div>
      </header>

      <main id="main-content" className="main" tabIndex={-1}>
        {showAuthScreen ? (
          <AuthScreen
            supabase={supabase}
            reason={authReason}
            mode={needsPasswordSetup ? "set-password" : "sign-in"}
            checking={checkingMe}
            adminKey={adminKey}
            onAdminKeyChange={handleAdminKeyChange}
            onSignedIn={(token) => {
              setAccessToken(token);
              setAuthReason(null);
              setRefreshTick((t) => t + 1);
            }}
            onPasswordSet={(token) => {
              if (token) setAccessToken(token);
              setNeedsPasswordSetup(false);
              setAuthReason(null);
              setRefreshTick((t) => t + 1);
            }}
          />
        ) : (
          <>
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
                operator={operator}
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
            {(view.name === "profile" || visitedTabs.includes("profile")) && (
              <div
                hidden={view.name !== "profile"}
                style={{ display: view.name === "profile" ? undefined : "none" }}
              >
                <ProfilePage
                  key={`profile-${refreshTick}`}
                  client={apiClient}
                  operator={operator}
                  active={view.name === "profile"}
                  onGoToGenerate={() => setView({ name: "generate" })}
                />
              </div>
            )}
            {(view.name === "generate" || visitedTabs.includes("generate")) && (
              <div
                hidden={view.name !== "generate"}
                style={{
                  display: view.name === "generate" ? undefined : "none",
                }}
              >
                <GenerateSuitePage
                  key={`generate-${refreshTick}`}
                  client={apiClient}
                  mockMode={usingMock}
                  operator={operator}
                  active={view.name === "generate"}
                />
              </div>
            )}
            {view.name === "cases" && (
              <CasesPage key={`cases-${refreshTick}`} client={apiClient} />
            )}
            {view.name === "apps" && (
              <AppsPage
                key={`apps-${refreshTick}`}
                client={apiClient}
                operator={operator}
              />
            )}
            {operator &&
              (view.name === "repo" || visitedTabs.includes("repo")) && (
                <div
                  hidden={view.name !== "repo"}
                  style={{ display: view.name === "repo" ? undefined : "none" }}
                >
                  <RepoAnalysisPage
                    key={`repo-${refreshTick}`}
                    client={apiClient}
                    active={view.name === "repo"}
                  />
                </div>
              )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
