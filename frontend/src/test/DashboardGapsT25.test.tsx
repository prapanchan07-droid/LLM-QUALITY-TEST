import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, createMockApiClient } from "../api";

describe("T25: Dashboard gaps", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("adds a fact by hand on ProfilePage and shows 422 errors verbatim", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    const addSpy = vi
      .spyOn(base, "addAppFact")
      .mockRejectedValueOnce(
        new ApiError("required value '60 days' is not in the answer", 422)
      )
      .mockResolvedValueOnce({
        id: "fact-manual-1",
        question: "What is the return window?",
        answer: "Returns accepted within 30 days.",
        required: [["30 days", "one month"]],
        language: "en",
        source: { kind: "owner" },
        confirmed: true,
        problem: null,
      });

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Profile" }));
    await user.click(
      await screen.findByRole("button", { name: "Add a fact" })
    );

    await user.type(
      screen.getByLabelText("Fact question"),
      "What is the return window?"
    );
    await user.type(
      screen.getByLabelText("Fact answer"),
      "Returns accepted within 30 days."
    );
    await user.type(
      screen.getByLabelText("Fact required values"),
      "30 days | one month"
    );
    await user.selectOptions(screen.getByLabelText("Fact language"), "en");

    await user.click(screen.getByRole("button", { name: "Save fact" }));
    expect(await screen.findByTestId("add-fact-error")).toHaveTextContent(
      "required value '60 days' is not in the answer"
    );

    await user.click(screen.getByRole("button", { name: "Save fact" }));
    expect(addSpy).toHaveBeenLastCalledWith("app-acme-mock", {
      question: "What is the return window?",
      answer: "Returns accepted within 30 days.",
      required: [["30 days", "one month"]],
      language: "en",
      confirmed: true,
    });
  });

  it("validates Gate settings, omits policy when unchanged, sends only changed keys, and shows policy used", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    const gateSpy = vi.spyOn(base, "createGate");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Gate" }));
    await screen.findByTestId("gate-settings-section");

    // 1. Choose baseline & candidate, then default / unchanged sends no policy key.
    await user.selectOptions(screen.getByLabelText("Baseline run"), "run-001");
    await user.selectOptions(
      screen.getByLabelText("Candidate run"),
      "run-errors-only"
    );
    await user.click(screen.getByRole("button", { name: "Run gate" }));
    expect(gateSpy).toHaveBeenCalledTimes(1);
    expect(gateSpy.mock.calls[0][0]).not.toHaveProperty("policy");
    expect(await screen.findByTestId("gate-policy-used")).toBeInTheDocument();

    // 2. Open settings and test invalid min_effect.
    await user.click(screen.getByText(/Gate settings \(optional/i));
    const minEffectInput = screen.getByLabelText("min_effect");
    await user.clear(minEffectInput);
    await user.type(minEffectInput, "1.5");
    await user.click(screen.getByRole("button", { name: "Run gate" }));
    expect(await screen.findByTestId("gate-policy-error")).toHaveTextContent(
      "min_effect must be a number between 0 and 1."
    );
    expect(gateSpy).toHaveBeenCalledTimes(1);

    // 3. Valid overrides send only changed keys.
    await user.clear(minEffectInput);
    await user.type(minEffectInput, "0.1");
    await user.selectOptions(screen.getByLabelText("On inconclusive"), "warn");
    await user.selectOptions(
      screen.getByLabelText("On broken language"),
      "warn"
    );
    await user.click(screen.getByRole("button", { name: "Run gate" }));
    expect(gateSpy).toHaveBeenCalledTimes(2);
    expect(gateSpy.mock.calls[1][0]).toEqual(
      expect.objectContaining({
        policy: {
          min_effect: 0.1,
          on_inconclusive: "warn",
          on_broken_language: "warn",
        },
      })
    );
  });

  it("sends optional model and prompt_version on RunsPage and offers 3 (default) and 5 repeats", async () => {
    const user = userEvent.setup({ delay: null });
    const base = createMockApiClient();
    const runSpy = vi.spyOn(base, "createRun");

    render(<App client={base} mockMode />);
    await screen.findByTestId("new-run-bar");

    expect(screen.getByLabelText("Repeats")).toHaveValue(3);
    expect(
      screen.getByText(/5 sends more messages/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "5" }));
    expect(screen.getByLabelText("Repeats")).toHaveValue(5);

    await user.type(screen.getByLabelText("Run model"), "gpt-4o-mini");
    await user.type(
      screen.getByLabelText("Run prompt version"),
      "v2-concise"
    );

    await user.click(screen.getByRole("button", { name: "Start run" }));
    expect(runSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        repeats: 5,
        config: { model: "gpt-4o-mini", prompt_version: "v2-concise" },
      })
    );
  });
});
