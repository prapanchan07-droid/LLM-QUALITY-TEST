import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, createMockApiClient } from "../api";
import { RunsPage } from "../components/RunsPage";

const CREATE_FIRST = /Create a version|Make a suite first/;

async function startButton() {
  return screen.findByRole("button", { name: "Start run" });
}

describe("Runs screen when versions or suites cannot be loaded", () => {
  it.each(["listAppVersions", "listAppSuites"] as const)(
    "shows the real error, not advice to create one (%s fails), and Retry works",
    async (method) => {
      const user = userEvent.setup();
      const client = createMockApiClient();
      // Not "once": choosing the default app reads the suites too.
      const lists = client as unknown as Record<typeof method, (appId: string) => Promise<unknown>>;
      const real = lists[method].bind(client);
      let broken = true;
      vi.spyOn(lists, method).mockImplementation((appId: string) =>
        broken ? Promise.reject(new ApiError("the server had a problem", 500)) : real(appId)
      );

      render(<RunsPage client={client} onSelectRun={() => {}} />);

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Could not load versions and suites: the server had a problem"
      );
      expect(screen.queryByText(CREATE_FIRST)).not.toBeInTheDocument();
      expect(screen.queryByText("No versions")).not.toBeInTheDocument();
      expect(screen.queryByText("No suites")).not.toBeInTheDocument();
      expect(await startButton()).toBeDisabled();

      broken = false;
      await user.click(screen.getByRole("button", { name: "Retry" }));
      const start = await startButton();
      await waitFor(() => expect(start).toBeEnabled());
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    }
  );

  it("asks for the admin key when that is what is wrong", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listAppVersions").mockRejectedValue(new ApiError("no", 401));

    render(<RunsPage client={client} onSelectRun={() => {}} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Enter the admin key");
    expect(screen.queryByText(CREATE_FIRST)).not.toBeInTheDocument();
  });

  it("does not keep the previous app's versions after switching to one that fails", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const [first] = await client.listApps();
    vi.spyOn(client, "listApps").mockResolvedValue([
      first,
      { id: "app-other", name: "Other app", created_at: "2026-12-02T00:00:00Z" },
    ]);
    const versions = client.listAppVersions.bind(client);
    vi.spyOn(client, "listAppVersions").mockImplementation((appId) =>
      appId === "app-other" ? Promise.reject(new ApiError("broken", 500)) : versions(appId)
    );

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const app = await screen.findByLabelText("Run app");
    await user.selectOptions(app, first.id);
    const start = await startButton();
    await waitFor(() => expect(start).toBeEnabled());

    await user.selectOptions(app, "app-other");
    expect(await screen.findByRole("alert")).toHaveTextContent("broken");
    expect(start).toBeDisabled();
    expect(screen.getByLabelText("Run version")).toHaveValue("");

    await user.selectOptions(app, first.id);
    await waitFor(() => expect(start).toBeEnabled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("cannot start a run with the last app's version while the next one is loading", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const [first] = await client.listApps();
    vi.spyOn(client, "listApps").mockResolvedValue([
      first,
      { id: "app-slow", name: "Slow app", created_at: "2026-12-02T00:00:00Z" },
    ]);
    const versions = client.listAppVersions.bind(client);
    vi.spyOn(client, "listAppVersions").mockImplementation((appId) =>
      appId === "app-slow" ? new Promise(() => {}) : versions(appId)
    );

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const app = await screen.findByLabelText("Run app");
    await user.selectOptions(app, first.id);
    const start = await startButton();
    await waitFor(() => expect(start).toBeEnabled());

    await user.selectOptions(app, "app-slow");
    expect(start).toBeDisabled();
    expect(screen.queryByText(CREATE_FIRST)).not.toBeInTheDocument();
  });

  it("does not say a version was not created when only the list could not be read again", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const start = await startButton();
    await waitFor(() => expect(start).toBeEnabled());

    // The mock client does not keep new versions, so the list is given here.
    const made = { id: "made", label: "v-new", notes: null, created_at: "2026-12-30T00:00:00Z" };
    vi.spyOn(client, "createAppVersion").mockResolvedValue({ id: made.id });
    const appId = screen.getByLabelText<HTMLSelectElement>("Run app").value;
    const old = await client.listAppVersions(appId);
    vi.spyOn(client, "listAppVersions")
      .mockRejectedValueOnce(new ApiError("list broke", 500))
      .mockResolvedValue([...old, made]);
    await user.click(screen.getByRole("button", { name: "New version" }));
    await user.type(screen.getByLabelText("New version label"), "v-new");
    await user.click(screen.getByRole("button", { name: "Create version" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load versions and suites: list broke"
    );
    expect(screen.getByText('Created version "v-new".')).toBeInTheDocument();
    expect(screen.queryByText(/Failed to create version/)).not.toBeInTheDocument();
    expect(start).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(start).toBeEnabled());
    const select = screen.getByLabelText<HTMLSelectElement>("Run version");
    expect(select.selectedOptions[0]).toHaveTextContent("v-new");
  });
});
