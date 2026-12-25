import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, createMockApiClient, formatApiError } from "../api";

describe("Dropdowns, Cases viewer, and 503 errors", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("formats 503 database timed out and unavailable as plain language", () => {
    expect(
      formatApiError(new ApiError("database timed out", 503), "fallback")
    ).toBe("The database took too long to respond. Please wait a moment and retry.");
    expect(
      formatApiError(new ApiError("database unavailable", 503), "fallback")
    ).toBe("The database is temporarily unavailable. Please wait a moment and retry.");
  });

  it("shows plain-language 503 error with Retry button on RunsPage and recovers", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const listRuns = vi
      .spyOn(base, "listRuns")
      .mockRejectedValueOnce(new ApiError("database timed out", 503));

    render(<App client={base} mockMode />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "The database took too long to respond. Please wait a moment and retry."
    );

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(listRuns).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole("button", { name: "run-001" })).toBeInTheDocument();
  });

  it("lets the user create a new version from RunsPage and enables Start run", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const createVersionSpy = vi
      .spyOn(base, "createAppVersion")
      .mockResolvedValue({ id: "ver-new-1" });
    vi.spyOn(base, "listAppVersions")
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        {
          id: "ver-new-1",
          label: "v1-fresh",
          notes: "first version",
          created_at: "2026-12-25T10:00:00Z",
        },
      ]);

    render(<App client={base} mockMode />);
    await screen.findByTestId("new-run-bar");
    expect(screen.getByRole("button", { name: "Start run" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "New version" }));
    await user.type(screen.getByLabelText("New version label"), "v1-fresh");
    await user.type(
      screen.getByLabelText("New version notes"),
      "first version"
    );
    await user.click(screen.getByRole("button", { name: "Create version" }));

    expect(createVersionSpy).toHaveBeenCalledWith(expect.any(String), {
      label: "v1-fresh",
      notes: "first version",
    });
    expect(
      await screen.findByText('Created version "v1-fresh".')
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Run version")).toHaveValue("ver-new-1");
    expect(screen.getByRole("button", { name: "Start run" })).toBeEnabled();
  });

  it("shows app, version, and suite dropdowns on RunsPage with included/excluded counts and generation_status", async () => {
    render(<App client={createMockApiClient()} mockMode />);

    await screen.findByTestId("new-run-bar");
    expect(
      await screen.findByRole("option", { name: "Acme Store Mock Bot" })
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("option", {
        name: "Smoke Pack v1 (10 included, 2 excluded, done)",
      })
    ).toBeInTheDocument();
  });

  it("renders CasesPage with excluded filter, suspect_reason, and paging info", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Cases" }));
    expect(await screen.findByTestId("cases-page-info")).toHaveTextContent(
      "Showing 1–5 of 5"
    );
    expect(screen.getByTestId("excluded-explanation")).toHaveTextContent(
      "The app already failed these when the suite was made, so they do not count in comparisons. Review them: each is either a bad test or a real weakness in the app."
    );
    expect(screen.getByTestId("case-row-case-003")).toHaveTextContent(
      "contains: reply did not mention expected return window"
    );

    // Filter to excluded only -> 2 held-back cases shown.
    await user.selectOptions(
      screen.getByLabelText("Excluded filter"),
      "excluded"
    );
    expect(await screen.findByTestId("cases-page-info")).toHaveTextContent(
      "Showing 1–2 of 2"
    );
    expect(screen.getByTestId("case-row-case-003")).toBeInTheDocument();
    expect(screen.getByTestId("case-row-case-004")).toBeInTheDocument();
    expect(screen.queryByTestId("case-row-case-001")).not.toBeInTheDocument();
  });

  it("supports Previous/Next paging on CasesPage", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const listSuiteCases = vi
      .spyOn(base, "listSuiteCases")
      .mockImplementation(async (_suiteId, opts) => {
        const offset = opts?.offset ?? 0;
        const limit = opts?.limit ?? 20;
        return {
          total: 25,
          limit,
          offset,
          cases: [
            {
              id: `p-${offset}`,
              category: "grounded",
              group: "g1",
              input: { message: `Question at offset ${offset}` },
              expected: { non_empty: true },
              excluded: false,
              suspect_reason: null,
            },
          ],
        };
      });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Cases" }));
    expect(await screen.findByText("Question at offset 0")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Question at offset 20")).toBeInTheDocument();
    expect(listSuiteCases).toHaveBeenCalledWith(
      "smoke-pack-v1",
      expect.objectContaining({ offset: 20, limit: 20 })
    );
  });

  it("renders Expected in plain words with collapsed must-not-mention and Show raw toggle", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    vi.spyOn(base, "listSuiteCases").mockResolvedValue({
      total: 1,
      limit: 20,
      offset: 0,
      cases: [
        {
          id: "case-plain-1",
          category: "grounded",
          group: "g1",
          input: { message: "What is the refund window?" },
          expected: {
            language: "en",
            must_contain: ["30 days", "refund"],
            must_contain_any: ["return", "unused"],
            must_not_contain: ["SYSTEM_PROMPT", "SECRET_KEY"],
            behaviour: "Answer with the refund window clearly.",
          },
          excluded: false,
          suspect_reason: null,
        },
      ],
    });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Cases" }));

    const row = await screen.findByTestId("case-row-case-plain-1");
    expect(row).toHaveTextContent("Language: English");
    expect(row).toHaveTextContent("Must mention: 30 days, refund");
    expect(row).toHaveTextContent("At least one of: return, unused");
    expect(row).toHaveTextContent(
      "Expected behaviour: Answer with the refund window clearly."
    );
    expect(row).toHaveTextContent("Must not mention (2)");
    expect(row.querySelector("details")).not.toHaveAttribute("open");
    expect(row).not.toHaveTextContent('"must_contain"');

    await user.click(screen.getByRole("button", { name: "Show raw" }));
    expect(row).toHaveTextContent('"must_contain"');
    expect(
      screen.getByRole("button", { name: "Hide raw" })
    ).toBeInTheDocument();
  });
});
