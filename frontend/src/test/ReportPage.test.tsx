import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, ApiError, createMockApiClient } from "../api";

describe("T23b: Report page and Profile secret phrases", () => {
  it("opens Quality report from Run detail, renders headline/tables/parts/weakest/held-back, toggles question_wrong, and exports", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const wrongSpy = vi.spyOn(base, "setCaseQuestionWrong");
    const blobSpy = vi.spyOn(base, "fetchRunReportBlob");
    const reportSpy = vi.spyOn(base, "getRunReport");

    render(<App client={base} mockMode />);
    await user.click(await screen.findByRole("button", { name: "run-001" }));
    await user.click(
      await screen.findByRole("button", { name: "Quality report" })
    );

    expect(
      await screen.findByTestId("report-sentences")
    ).toHaveTextContent("18 of 20 questions were always right.");
    expect(screen.getByTestId("report-headline")).toHaveTextContent("87%");
    expect(screen.getByTestId("report-headline")).toHaveTextContent(
      "72% to 96%"
    );
    expect(screen.getByText("too few to judge")).toBeInTheDocument();
    expect(screen.getByTestId("report-failed-parts")).toHaveTextContent(
      "Answer generation: 1"
    );
    expect(screen.getByTestId("report-weakest-facts")).toHaveTextContent(
      "What is the return window?"
    );

    const hbSection = screen.getByTestId("report-held-back");
    expect(hbSection).toHaveTextContent(
      "The chatbot failed these when the suite was made. They count as wrong, unless the question itself is wrong."
    );
    await user.click(
      within(hbSection).getByRole("button", { name: "The question is wrong" })
    );
    expect(wrongSpy).toHaveBeenCalledWith("smoke-pack-v1", "tc-held-1", true);
    expect(reportSpy).toHaveBeenCalledTimes(2);

    // Export HTML and CSV via authenticated blob fetch.
    const createObj = vi.fn(() => "blob:mock");
    const revokeObj = vi.fn();
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: createObj,
      revokeObjectURL: revokeObj,
    });
    await user.click(screen.getByRole("button", { name: "Download HTML" }));
    await user.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(blobSpy).toHaveBeenCalledWith("run-001", "html");
    expect(blobSpy).toHaveBeenCalledWith("run-001", "csv");
    vi.unstubAllGlobals();
  });

  it("shows 'Evaluate this run first' on 409 from report endpoint", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const client: ApiClient = {
      ...base,
      getRunReport: vi
        .fn()
        .mockRejectedValue(new ApiError("not evaluated", 409)),
    };
    render(<App client={client} mockMode />);
    await user.click(await screen.findByRole("button", { name: "run-001" }));
    await user.click(
      await screen.findByRole("button", { name: "Quality report" })
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Evaluate this run first"
    );
  });

  it("shows plain-list suggestions, warns on unprotected suggested secrets, and adds/removes secret phrases on Profile", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const updateProfileSpy = vi
      .spyOn(base, "updateAppProfile")
      .mockImplementation(async (id, patch) => {
        const cur = await base.getAppProfile(id);
        return {
          ...cur,
          about: { ...cur.about, ...patch },
        };
      });
    vi.spyOn(base, "getAppProfile").mockResolvedValue({
      about: {
        purpose: "Support",
        users: "Customers",
        languages: ["en"],
        allowed_topics: [],
        forbidden_topics: [],
        secret_phrases: ["EXISTING-SECRET"],
        tools: [],
        off_topic: "refuse",
        off_topic_questions: [],
      },
      draft: {
        status: "done",
        error: null,
        suggestions: {
          purpose: "Acme Support Assistant",
          secret_phrases: ["INTERNAL-OPS-TOKEN"],
        },
        report: { facts: 0 },
      },
      counts: { confirmed: 0, unconfirmed: 0, with_problem: 0 },
      facts: [],
    });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Profile" }));

    const suggestions = await screen.findByTestId("profile-suggestions");
    expect(suggestions).toHaveTextContent("Purpose: Acme Support Assistant");
    expect(suggestions).not.toHaveTextContent('"purpose"');
    expect(
      screen.getByTestId("unprotected-secrets-warning")
    ).toHaveTextContent("INTERNAL-OPS-TOKEN");

    // Add secret phrase
    await user.type(
      screen.getByLabelText("Add secret phrase"),
      "INTERNAL-OPS-TOKEN"
    );
    await user.click(
      screen.getByRole("button", { name: "Add secret phrase" })
    );
    expect(updateProfileSpy).toHaveBeenCalledWith(expect.any(String), {
      secret_phrases: ["EXISTING-SECRET", "INTERNAL-OPS-TOKEN"],
    });

    // Remove existing secret phrase
    const removeButtons = screen.getAllByRole("button", { name: "Remove" });
    await user.click(removeButtons[0]);
    expect(updateProfileSpy).toHaveBeenCalledWith(expect.any(String), {
      secret_phrases: ["INTERNAL-OPS-TOKEN"],
    });
  });
});
