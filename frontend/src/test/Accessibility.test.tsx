import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../App";
import { createMockApiClient } from "../api";

describe("PART 5: accessibility", () => {
  it("provides a skip link to main content and sets aria-current on the active nav button", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");

    const runsBtn = screen.getByRole("button", { name: "Runs" });
    expect(runsBtn).toHaveAttribute("aria-current", "page");

    const gateBtn = screen.getByRole("button", { name: "Gate" });
    await user.click(gateBtn);
    expect(gateBtn).toHaveAttribute("aria-current", "page");
    expect(runsBtn).not.toHaveAttribute("aria-current");
  });
});
