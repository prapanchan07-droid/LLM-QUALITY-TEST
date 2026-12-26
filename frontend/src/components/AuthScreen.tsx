import { FormEvent, useState } from "react";
import { SupabaseClient } from "@supabase/supabase-js";

interface AuthScreenProps {
  supabase: SupabaseClient | null;
  reason?: string | null;
  mode: "sign-in" | "set-password";
  checking?: boolean;
  adminKey?: string;
  onAdminKeyChange?: (value: string) => void;
  onSignedIn: (accessToken: string) => void;
  onPasswordSet: (accessToken: string | null) => void;
}

export function AuthScreen({
  supabase,
  reason,
  mode,
  checking = false,
  adminKey = "",
  onAdminKeyChange,
  onSignedIn,
  onPasswordSet,
}: AuthScreenProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [draftAdminKey, setDraftAdminKey] = useState(adminKey);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  function handleApplyAdminKey(e: FormEvent) {
    e.preventDefault();
    if (!onAdminKeyChange) return;
    onAdminKeyChange(draftAdminKey.trim());
  }

  async function handleSignIn(e: FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setError(null);
    setMessage(null);
    setSubmitting(true);
    try {
      const { data, error: authError } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (authError) {
        setError(authError.message);
        return;
      }
      const token = data.session?.access_token;
      if (!token) {
        setError("Sign-in succeeded, but no access token was returned.");
        return;
      }
      setPassword("");
      onSignedIn(token);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSetPassword(e: FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setError(null);
    setMessage(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const { error: updateError } = await supabase.auth.updateUser({
        password,
      });
      if (updateError) {
        setError(updateError.message);
        return;
      }
      const { data } = await supabase.auth.getSession();
      setPassword("");
      setConfirmPassword("");
      setMessage("Password saved.");
      onPasswordSet(data.session?.access_token ?? null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not save password.");
    } finally {
      setSubmitting(false);
    }
  }

  if (mode === "set-password") {
    return (
      <section
        className="panel"
        style={{ maxWidth: "460px", margin: "3rem auto" }}
        data-testid="set-password-screen"
      >
        <h2>Set your password</h2>
        <p className="muted small-note">
          Welcome! Choose a password for your invited account.
        </p>
        <form onSubmit={handleSetPassword} className="gen-form">
          <label className="control-label">
            <span>New password</span>
            <input
              type="password"
              aria-label="New password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <label className="control-label">
            <span>Confirm password</span>
            <input
              type="password"
              aria-label="Confirm password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
          </label>
          {error && (
            <div className="state-box state-error" role="alert">
              {error}
            </div>
          )}
          {message && (
            <div className="state-box state-info" role="status">
              {message}
            </div>
          )}
          <button
            type="submit"
            className="btn-primary"
            disabled={submitting || !supabase}
          >
            {submitting ? "Saving…" : "Save password"}
          </button>
        </form>
      </section>
    );
  }

  return (
    <section
      className="panel"
      style={{ maxWidth: "460px", margin: "3rem auto" }}
      data-testid="sign-in-screen"
    >
      <h2>Sign in</h2>
      {reason && (
        <div
          className="state-box state-error"
          role="alert"
          data-testid="sign-in-reason"
          style={{ marginBottom: "0.75rem" }}
        >
          {reason}
        </div>
      )}
      {supabase && (
        <>
          <p className="muted small-note">
            Sign in with your invited email and password. New accounts are
            invite-only.
          </p>
          <form onSubmit={handleSignIn} className="gen-form">
            <label className="control-label">
              <span>Email</span>
              <input
                type="email"
                aria-label="Email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>
            <label className="control-label">
              <span>Password</span>
              <input
                type="password"
                aria-label="Password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </label>
            {error && (
              <div className="state-box state-error" role="alert">
                {error}
              </div>
            )}
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </>
      )}
      {onAdminKeyChange && (
        <form
          onSubmit={handleApplyAdminKey}
          className="gen-form"
          data-testid="local-admin-key-form"
          style={
            supabase
              ? {
                  marginTop: "1.25rem",
                  paddingTop: "1rem",
                  borderTop: "1px solid var(--border, #e2e8f0)",
                }
              : undefined
          }
        >
          <p className="muted small-note">
            {supabase
              ? "For local setup (when sign-in is off on the API): enter the admin key below."
              : "Supabase sign-in is not configured in this build. For local setup, enter the admin key below."}
          </p>
          <label className="control-label">
            <span>Admin key (local setup)</span>
            <input
              type="password"
              aria-label="Admin key"
              placeholder="Bearer key"
              autoComplete="off"
              value={draftAdminKey}
              onChange={(e) => setDraftAdminKey(e.target.value)}
            />
          </label>
          <button
            type="submit"
            className={supabase ? "btn-secondary" : "btn-primary"}
            disabled={checking}
          >
            {checking ? "Checking…" : "Apply key"}
          </button>
        </form>
      )}
    </section>
  );
}
