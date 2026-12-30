import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";
import { RunsPage } from "../components/RunsPage";

describe("PART 3: plain words and first-time empty states", () => {
  it("explains that Repo analysis keeps results across tab switches until reload", async () => {
    const client = createMockApiClient();
    render(<RepoAnalysisPage client={client} active />);
    expect(
      await screen.findByText(/switching tabs keeps the result/i)
    ).toBeInTheDocument();
  });

  it("guides a first-time user when there are no runs yet", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listRuns").mockResolvedValue([]);
    render(<RunsPage client={client} onSelectRun={() => {}} />);
    expect(await screen.findByText(/No runs yet\./i)).toBeInTheDocument();
    expect(screen.getByText(/Generate suite/i)).toBeInTheDocument();
  });
});
