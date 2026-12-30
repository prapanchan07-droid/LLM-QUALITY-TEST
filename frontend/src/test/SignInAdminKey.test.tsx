import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SupabaseClient } from "@supabase/supabase-js";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { saveAdminKey } from "../api/client";

/** A browser that still holds a session whose token the API refuses. */
function staleSession() {
  return {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: { access_token: "refused-token" } } }),
      onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
      signOut: vi.fn().mockResolvedValue({ error: null }),
    },
  };
}

describe("an admin key typed on the sign-in screen", () => {
  afterEach(() => {
    saveAdminKey("");
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("is sent, not the session token that the API refused", async () => {
    vi.stubEnv("VITE_USE_MOCK", "false");
    const sent: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const key = new Headers(init?.headers).get("Authorization") ?? "";
      sent.push(key);
      if (key !== "Bearer the-admin-key") {
        return new Response(JSON.stringify({ detail: "sign in, or send the admin key" }), { status: 401 });
      }
      const body = String(url).endsWith("/me") ? { user_id: "op", operator: true, sign_in: true } : [];
      return new Response(JSON.stringify(body), { status: 200 });
    }));
    const supabase = staleSession();
    const user = userEvent.setup();
    render(<App mockMode={false} supabaseClient={supabase as unknown as SupabaseClient} />);

    await screen.findByTestId("sign-in-screen");
    await user.type(screen.getByLabelText("Admin key"), "the-admin-key");
    await user.click(screen.getByRole("button", { name: /use key|apply|save|continue/i }));

    await waitFor(() => expect(screen.queryByTestId("sign-in-screen")).not.toBeInTheDocument());
    expect(sent).toContain("Bearer the-admin-key");
    expect(supabase.auth.signOut).toHaveBeenCalledWith({ scope: "local" });
  });
});
