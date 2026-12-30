import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError, createMockApiClient, formatApiError } from "../api";
import { GenerateSuitePage } from "../components/GenerateSuitePage";
import { RunDetailPage } from "../components/RunDetailPage";
import { RunsPage } from "../components/RunsPage";

describe("Job 1: stopped run reason, archived app guards, and limit/account errors", () => {
  it("formats new limit and account errors in plain English", () => {
    expect(
      formatApiError(
        new ApiError("the admin key has no account: QE_OPERATOR_ID is empty", 403),
        "fallback"
      )
    ).toContain("QE_OPERATOR_ID");

    expect(
      formatApiError(
        new ApiError("this app is archived and cannot start new runs; restore it first", 409),
        "fallback"
      )
    ).toContain("Restore it on the Apps page");

    expect(
      formatApiError(new ApiError("daily_limit can be at most 2000", 422), "fallback")
    ).toBe("Daily message limit cannot be higher than 2000.");

    expect(
      formatApiError(
        new ApiError("you have 2 runs going, and at most 2 may go at once. Wait until one of them has finished", 429),
        "fallback"
      )
    ).toContain("already have 2 active runs (limit: 2 at once)");

    expect(
      formatApiError(
        new ApiError("you have 1 test suite being made, and at most 1 may be made at once. Wait until that has finished", 429),
        "fallback"
      )
    ).toContain("already have 1 test suite(s) being generated (limit: 1 at once)");
  });

  it("shows why a run stopped next to Continue when the app is active", async () => {
    const base = createMockApiClient();
    const run = await base.getRun("run-001");
    const client = {
      ...base,
      listApps: vi.fn().mockResolvedValue([
        { id: "app-1", name: "Demo", created_at: "2026-12-01T00:00:00Z", archived_at: null },
      ]),
      getRun: vi.fn().mockResolvedValue({
        ...run,
        app_name: "Demo",
        status: "completed",
        incomplete: true,
        error: "Daily message limit reached",
        expected_results: 20,
      }),
    };

    render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();
    });
    expect(screen.getByTestId("run-stopped-reason")).toHaveTextContent(
      "Stopped because: Daily message limit reached"
    );
  });

  it("hides Continue when the run belongs to an archived app", async () => {
    const base = createMockApiClient();
    const run = await base.getRun("run-001");
    const client = {
      ...base,
      listApps: vi.fn().mockResolvedValue([
        {
          id: "app-old",
          name: "Old Demo",
          created_at: "2026-12-01T00:00:00Z",
          archived_at: "2026-12-20T00:00:00Z",
        },
      ]),
      getRun: vi.fn().mockResolvedValue({
        ...run,
        app_name: "Old Demo",
        status: "completed",
        incomplete: true,
        expected_results: 20,
      }),
    };

    render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );

    await waitFor(() => {
      expect(screen.getByTestId("archived-continue-hidden")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
  });

  it("hides Import recorded answers on RunsPage for an archived app", async () => {
    const base = createMockApiClient();
    const client = {
      ...base,
      listApps: vi.fn().mockResolvedValue([
        {
          id: "app-arch",
          name: "Old App",
          created_at: "2026-12-01T00:00:00Z",
          archived_at: "2026-12-20T00:00:00Z",
        },
      ]),
      listAppVersions: vi.fn().mockResolvedValue([]),
      listAppSuites: vi.fn().mockResolvedValue([]),
    };

    render(<RunsPage client={client} onSelectRun={() => {}} />);

    await waitFor(() => {
      expect(screen.getByTestId("archived-import-hidden")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Import answers" })).not.toBeInTheDocument();
  });

  it("hides Generate suite button on GenerateSuitePage for an archived app", async () => {
    const base = createMockApiClient();
    const client = {
      ...base,
      listApps: vi.fn().mockResolvedValue([
        {
          id: "app-arch",
          name: "Old App",
          created_at: "2026-12-01T00:00:00Z",
          archived_at: "2026-12-20T00:00:00Z",
        },
      ]),
      listAppSuites: vi.fn().mockResolvedValue([]),
    };

    render(<GenerateSuitePage client={client} />);

    await waitFor(() => {
      expect(screen.getByTestId("archived-generate-hidden")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Generate suite" })).not.toBeInTheDocument();
  });
});
