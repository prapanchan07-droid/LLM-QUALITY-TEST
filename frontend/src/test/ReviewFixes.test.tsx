import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, AppListItem, createMockApiClient } from "../api";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";
import { RunsPage } from "../components/RunsPage";
import css from "../index.css?raw";

/** Every "selector { declarations }" of the stylesheet, also inside @media. */
function rules(): { selectors: string[]; body: string }[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({
    selectors: m[1].split(",").map((s) => s.trim()),
    body: m[2],
  }));
}

// jsdom lays nothing out, so these two only guard the rules. What they look like
// was checked in a real browser.
describe("stylesheet", () => {
  it("does not let a table split short words between lines", () => {
    const all = rules();
    const reset = all.find((r) => r.selectors.includes(".main table"));
    expect(reset?.selectors).toContain(".main button");
    expect(reset?.body).toContain("overflow-wrap: break-word");
    const cells = all.filter((r) => r.selectors.some((s) => /\b(td|th)\b/.test(s)));
    for (const r of cells) expect(r.body).not.toMatch(/overflow-wrap:\s*anywhere|word-break:\s*break/);
    // Unlike overflow-wrap, this is not undone by the rule for tables.
    const inherited = all.filter((r) => /word-break:\s*break/.test(r.body)).flatMap((r) => r.selectors);
    expect(inherited).toEqual([".json-block"]);
  });

  it("keeps the top bar as wide as the page on large windows", () => {
    const wide = css.slice(css.indexOf("@media (min-width: 1440px)"));
    expect(wide.slice(0, wide.indexOf("max-width: 1280px"))).toContain(".topbar-inner");
  });
});

describe("Runs screen", () => {
  it("keeps the runs on screen when a run cannot be started", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const runs = await client.listRuns();
    vi.spyOn(client, "createRun").mockRejectedValue(new ApiError("no message is left for today", 409));

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const start = await screen.findByRole("button", { name: "Start run" });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not start the run: no message is left for today"
    );
    expect(screen.getByRole("button", { name: runs[0].id })).toBeInTheDocument();
    expect(screen.queryByText(/Error loading runs/)).not.toBeInTheDocument();
  });

  it("does not say a run failed to start when only the list could not be read again", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const runs = await client.listRuns();
    vi.spyOn(client, "listRuns")
      .mockResolvedValueOnce(runs.filter((r) => r.status === "completed"))
      .mockRejectedValue(new TypeError("Failed to fetch"));

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const start = await screen.findByRole("button", { name: "Start run" });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);

    expect(await screen.findByRole("alert")).toHaveTextContent("Error loading runs");
    expect(screen.getByText(/Started run/)).toBeInTheDocument();
    expect(screen.queryByText(/Could not start the run/)).not.toBeInTheDocument();
  });

  it("does not point to a button above when there is no app yet", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listRuns").mockResolvedValue([]);
    vi.spyOn(client, "listApps").mockResolvedValue([]);

    render(<RunsPage client={client} onSelectRun={() => {}} />);

    const note = await screen.findByText(/No runs yet/);
    expect(note).not.toHaveTextContent("above");
    expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
  });
});

describe("Repository analysis", () => {
  const APPS: AppListItem[] = [
    { id: "app-1", name: "Acme Bot", created_at: "2026-12-28T10:00:00Z" },
    { id: "app-2", name: "Other Bot", created_at: "2026-12-28T11:00:00Z" },
  ];

  it("never offers one app's findings to another app", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    vi.spyOn(client, "listApps").mockResolvedValue(APPS);
    const analyse = vi.spyOn(client, "analyseRepository");

    render(<RepoAnalysisPage client={client} active />);
    const app = await screen.findByLabelText("App");
    await waitFor(() => expect(app).toBeEnabled());
    await user.selectOptions(app, "app-1");
    await user.type(screen.getByLabelText("GitHub repository URL"), "https://github.com/example/bot");
    await user.click(screen.getByRole("button", { name: "Analyze repository" }));
    expect(await screen.findByTestId("repo-not-read-section")).toBeInTheDocument();

    await user.selectOptions(app, "app-2");

    expect(screen.queryByTestId("repo-not-read-section")).not.toBeInTheDocument();
    expect(screen.queryByTestId("repo-take-panel")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Acme Bot");

    // Back to the first app: its results are still there, without asking again.
    await user.selectOptions(app, "app-1");
    expect(screen.getByTestId("repo-not-read-section")).toBeInTheDocument();
    expect(analyse).toHaveBeenCalledTimes(1);
  });
});
