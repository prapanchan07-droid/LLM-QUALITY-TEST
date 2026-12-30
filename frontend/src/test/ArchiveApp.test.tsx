import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError, AppListItem } from "../api";
import { AppsPage } from "../components/AppsPage";

describe("Archive app on AppsPage", () => {
  it("asks for confirmation before archiving, toggles Show archived, and restores", async () => {
    const user = userEvent.setup();
    const activeApp: AppListItem = {
      id: "app-active",
      name: "Active Bot",
      created_at: "2026-12-01T00:00:00Z",
      archived_at: null,
    };
    const archivedApp: AppListItem = {
      id: "app-old",
      name: "Old Bot",
      created_at: "2026-11-01T00:00:00Z",
      archived_at: "2026-12-15T10:00:00Z",
    };

    const listApps = vi
      .fn()
      .mockImplementation(async (_limit = 200, includeArchived = false) =>
        includeArchived ? [activeApp, archivedApp] : [activeApp]
      );
    const archiveApp = vi
      .fn()
      .mockResolvedValue({ id: activeApp.id, archived_at: "2026-12-29T12:00:00Z" });
    const restoreApp = vi
      .fn()
      .mockResolvedValue({ id: archivedApp.id, archived_at: null });

    const client = {
      listApps,
      archiveApp,
      restoreApp,
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator />);

    expect(await screen.findByText("Active Bot")).toBeInTheDocument();
    expect(screen.queryByText("Old Bot")).not.toBeInTheDocument();

    // Click Archive -> asks for confirmation; Cancel does not archive.
    await user.click(screen.getByTestId("archive-app-app-active"));
    expect(screen.getByTestId("confirm-archive-app-active")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(archiveApp).not.toHaveBeenCalled();

    // Confirm archive calls archiveApp.
    await user.click(screen.getByTestId("archive-app-app-active"));
    await user.click(screen.getByTestId("confirm-archive-app-active"));
    await waitFor(() => {
      expect(archiveApp).toHaveBeenCalledWith("app-active");
    });
    expect(await screen.findByTestId("archive-message")).toHaveTextContent(
      'Archived "Active Bot"'
    );

    // Toggle "Show archived" -> fetches includeArchived=true and shows Restore.
    await user.click(screen.getByTestId("show-archived-toggle"));
    await waitFor(() => {
      expect(listApps).toHaveBeenCalledWith(200, true);
    });
    expect(await screen.findByText("Old Bot")).toBeInTheDocument();
    expect(screen.getByTestId("archived-badge-app-old")).toHaveTextContent("archived");

    await user.click(screen.getByTestId("restore-app-app-old"));
    await waitFor(() => {
      expect(restoreApp).toHaveBeenCalledWith("app-old");
    });
    expect(await screen.findByTestId("archive-message")).toHaveTextContent(
      'Restored "Old Bot"'
    );
  });

  it("explains that migration 017 is needed when archive returns 503", async () => {
    const user = userEvent.setup();
    const msg =
      "archiving apps needs migration 017 (017_archive_apps.sql) to be applied first";
    const client = {
      listApps: vi.fn().mockResolvedValue([
        {
          id: "app-1",
          name: "Legacy Bot",
          created_at: "2026-12-01T00:00:00Z",
          archived_at: null,
        },
      ]),
      archiveApp: vi.fn().mockRejectedValue(new ApiError(msg, 503)),
      restoreApp: vi.fn(),
    } as unknown as ApiClient;

    render(<AppsPage client={client} operator />);
    expect(await screen.findByText("Legacy Bot")).toBeInTheDocument();

    await user.click(screen.getByTestId("archive-app-app-1"));
    await user.click(screen.getByTestId("confirm-archive-app-1"));

    expect(await screen.findByTestId("archive-error")).toHaveTextContent(
      "migration 017"
    );
  });
});
