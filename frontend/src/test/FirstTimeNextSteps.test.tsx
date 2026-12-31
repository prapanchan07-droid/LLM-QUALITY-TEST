import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { createMockApiClient } from "../api";
import { AppsPage } from "../components/AppsPage";
import { CasesPage } from "../components/CasesPage";
import { ComparePage } from "../components/ComparePage";
import { GatePage } from "../components/GatePage";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { ProfilePage } from "../components/ProfilePage";
import { ReportPage } from "../components/ReportPage";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";
import { RunDetailPage } from "../components/RunDetailPage";
import { RunsPage } from "../components/RunsPage";

describe("Job 2: Next step guidance and readable Quality report", () => {
  const client = createMockApiClient();

  it.each([
    ["RunsPage", () => <RunsPage client={client} onSelectRun={() => {}} />],
    ["RunDetailPage", () => <RunDetailPage client={client} runId="run-001" onBack={() => {}} />],
    ["ComparePage", () => <ComparePage client={client} />],
    ["GatePage", () => <GatePage client={client} />],
    ["ProfilePage", () => <ProfilePage client={client} />],
    ["GenerateSuitePage", () => <GenerateSuitePage client={client} />],
    ["CasesPage", () => <CasesPage client={client} />],
    ["AppsPage", () => <AppsPage client={client} />],
    ["RepoAnalysisPage", () => <RepoAnalysisPage client={client} />],
  ])("shows a clear Next step note on %s", async (_name, renderFn) => {
    render(renderFn());
    await waitFor(() => {
      expect(screen.getByTestId("screen-next-step")).toHaveTextContent(/Next step:/i);
    });
  });

  it("shows a plain-English reading guide on ReportPage", async () => {
    render(<ReportPage client={client} runId="run-001" onBack={() => {}} />);
    await waitFor(() => {
      expect(screen.getByTestId("report-reading-guide")).toHaveTextContent(
        /How to read this report/i
      );
    });
  });
});
