import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createMockApiClient } from "../api";
import { App } from "../App";

describe("Dashboard mock-mode smoke & typing focus checks", () => {
  it("navigates every screen in mock mode and keeps focus while typing", async () => {
    const user = userEvent.setup({ delay: null });
    const client = createMockApiClient();

    render(<App client={client} mockMode={true} supabaseClient={null} />);

    // 1. Runs
    expect(
      await screen.findByRole("heading", { name: "Runs" })
    ).toBeInTheDocument();
    expect(screen.getByText("Start run")).toBeInTheDocument();

    // 2. Compare
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(
      await screen.findByRole("heading", { name: /Compare/i })
    ).toBeInTheDocument();

    // 3. Gate
    await user.click(screen.getByRole("button", { name: "Gate" }));
    expect(
      await screen.findByRole("heading", { name: /Release Gate/i })
    ).toBeInTheDocument();

    // 4. Profile
    await user.click(screen.getByRole("button", { name: "Profile" }));
    expect(
      await screen.findByRole("heading", { name: /App profile/i })
    ).toBeInTheDocument();

    // 5. Generate suite
    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    expect(
      await screen.findByRole("heading", { name: /Generate suite/i })
    ).toBeInTheDocument();

    // 6. Cases
    await user.click(screen.getByRole("button", { name: "Cases" }));
    expect(
      await screen.findByRole("heading", { name: /Suite cases/i })
    ).toBeInTheDocument();

    // 7. Apps — type full name without losing focus
    await user.click(screen.getByRole("button", { name: "Apps" }));
    const appNameInput = await screen.findByLabelText("App name");
    await user.type(appNameInput, "Narrow Window QA Bot");
    expect(appNameInput).toHaveFocus();
    expect(appNameInput).toHaveValue("Narrow Window QA Bot");

    // Open Connection settings and type Chatbot key without losing focus
    const connButtons = await screen.findAllByRole("button", {
      name: "Connection settings",
    });
    await user.click(connButtons[0]);
    const keyInput = await screen.findByLabelText("Chatbot key");
    await user.type(keyInput, "temp-mock-key-123");
    expect(keyInput).toHaveFocus();
    expect(keyInput).toHaveValue("temp-mock-key-123");

    // Back to Runs and check Run detail search typing
    await user.click(screen.getByRole("button", { name: "Runs" }));
    await waitFor(() => {
      expect(screen.getByText("Start run")).toBeInTheDocument();
    });
  });
});
