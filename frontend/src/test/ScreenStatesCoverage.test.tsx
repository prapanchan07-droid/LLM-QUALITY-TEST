import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { AppsPage } from "../components/AppsPage";
import { CasesPage } from "../components/CasesPage";
import { ComparePage } from "../components/ComparePage";
import { GatePage } from "../components/GatePage";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { ProfilePage } from "../components/ProfilePage";

describe("PART 7: empty, error, and disabled-reason screen states", () => {
  it("ComparePage shows disabled reason when fewer than 2 runs exist", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listRuns").mockResolvedValue([]);
    vi.spyOn(client, "listComparisons").mockResolvedValue([]);
    render(<ComparePage client={client} />);
    expect(
      await screen.findByText(/Select a baseline and candidate run from the same suite/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Compare" })).toBeDisabled();
  });

  it("GatePage shows disabled reason when fewer than 2 runs exist", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listRuns").mockResolvedValue([]);
    vi.spyOn(client, "listGates").mockResolvedValue([]);
    render(<GatePage client={client} />);
    expect(
      await screen.findByText(/Choose two different runs from the same suite/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run gate" })).toBeDisabled();
  });

  it("AppsPage shows empty state and Retry button on load error", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listApps").mockRejectedValueOnce(new Error("boom"));
    render(<AppsPage client={client} operator />);
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("GenerateSuitePage explains disabled submit buttons when there are no apps", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listApps").mockResolvedValue([]);
    render(<GenerateSuitePage client={client} operator active />);
    const reasons = await screen.findAllByText("Create or choose an app first.");
    expect(reasons.length).toBeGreaterThanOrEqual(3);
  });

  it("ProfilePage shows clean error when app list fails", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listApps").mockRejectedValueOnce(new Error("offline"));
    render(<ProfilePage client={client} operator active />);
    expect(await screen.findByRole("alert")).toHaveTextContent("offline");
  });

  it("CasesPage shows empty state when no suites exist", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listAppSuites").mockResolvedValue([]);
    render(<CasesPage client={client} />);
    expect(await screen.findByText(/No suites/i)).toBeInTheDocument();
  });
});
