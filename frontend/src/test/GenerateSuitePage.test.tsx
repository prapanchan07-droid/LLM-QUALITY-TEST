import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiClient, createMockApiClient } from "../api";
import { MOCK_SUITE_GENERATIONS } from "../mocks/data";

describe("GenerateSuitePage", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows external LLM privacy warning when discovery checkbox is checked", async () => {
    const user = userEvent.setup();
    render(<App client={createMockApiClient()} mockMode />);

    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    expect(
      screen.queryByTestId("external-llm-warning")
    ).not.toBeInTheDocument();
    expect(screen.getByTestId("no-external-llm-note")).toHaveTextContent(
      "nothing is sent to an AI provider"
    );

    await user.click(
      screen.getByLabelText("Allow external LLM (discovery mode)")
    );
    expect(screen.getByTestId("external-llm-warning")).toHaveTextContent(
      "free-tier LLM provider"
    );
    expect(screen.getByTestId("external-llm-warning")).toHaveTextContent(
      "Never use real user data"
    );
    expect(screen.getByTestId("external-llm-warning")).toHaveTextContent(
      "Your seed file or profile facts"
    );
    expect(
      screen.queryByTestId("no-external-llm-note")
    ).not.toBeInTheDocument();
  });

  it("validates seed file or external LLM flag before submitting", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const client = {
      ...base,
      getAppProfile: vi.fn().mockResolvedValue({
        about: {
          purpose: "",
          users: "",
          languages: [],
          allowed_topics: [],
          forbidden_topics: [],
          secret_phrases: [],
          tools: [],
          off_topic: "refuse",
          off_topic_questions: [],
        },
        draft: null,
        counts: { confirmed: 0, unconfirmed: 0, with_problem: 0 },
        facts: [],
      }),
    };
    render(<App client={client} mockMode />);

    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    const buttons = screen.getAllByRole("button", { name: "Generate suite" });
    await user.click(buttons[buttons.length - 1]);

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Provide a seed file (markdown or JSON)"
    );
  });

  it("submits template-only suite generation and displays path, model, metric counts, suspect count, warnings, and review", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const genSpy = vi.spyOn(base, "generateSuite");

    render(<App client={base} mockMode />);
    await user.click(screen.getByRole("button", { name: "Generate suite" }));
    await screen.findByRole("option", { name: "Acme Store Mock Bot" });

    await user.type(
      screen.getByLabelText("Seed file text"),
      "## Facts\n### en\nQ: Hi?\nA: Hello."
    );
    const buttons = screen.getAllByRole("button", { name: "Generate suite" });
    await user.click(buttons[buttons.length - 1]);

    expect(genSpy).toHaveBeenCalledWith(
      "app-acme-mock",
      expect.objectContaining({ use_llm: false })
    );

    expect(await screen.findByTestId("gen-status-badge")).toHaveTextContent(
      "done"
    );
    expect(screen.getByTestId("gen-path")).toHaveTextContent("Path: template");
    expect(screen.getByTestId("gen-model")).toHaveTextContent(
      "none (templates only)"
    );
    expect(screen.getByTestId("gen-suspect")).toHaveTextContent(
      "6 excluded as suspect"
    );
    expect(screen.getByTestId("gen-metric-counts")).toHaveTextContent(
      "contains"
    );
    expect(screen.getByTestId("gen-warnings")).toHaveTextContent(
      "fewer than 30 groups"
    );
    expect(screen.getByTestId("gen-review")).toHaveTextContent(
      "Suite review"
    );
  });

  it("polls every 5s while running and stops when done", async () => {
    vi.useFakeTimers();
    const runningStatus = {
      suite_id: "suite-poll-1",
      status: "running" as const,
      error: null,
      metadata: null,
    };
    const doneStatus = {
      ...MOCK_SUITE_GENERATIONS["suite-gen-sample"],
      suite_id: "suite-poll-1",
    };

    const getSuiteGeneration = vi
      .fn()
      .mockResolvedValueOnce(runningStatus)
      .mockResolvedValue(doneStatus);

    const client: ApiClient = {
      ...createMockApiClient(),
      generateSuite: vi
        .fn()
        .mockResolvedValue({ suite_id: "suite-poll-1", status: "running" }),
      getSuiteGeneration,
    };

    render(<App client={client} mockMode />);

    await act(async () => {
      screen.getByRole("button", { name: "Generate suite" }).click();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    const input = screen.getByLabelText("Seed file text") as HTMLTextAreaElement;
    // Set seed text via native setter + input event for fake-timer test speed.
    await act(async () => {
      Object.getOwnPropertyDescriptor(
        HTMLTextAreaElement.prototype,
        "value"
      )?.set?.call(input, "## Facts\n### en\nQ: Hi?\nA: Hello.");
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });

    const buttons = screen.getAllByRole("button", { name: "Generate suite" });
    await act(async () => {
      buttons[buttons.length - 1].click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(getSuiteGeneration).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("gen-working")).toHaveTextContent(
      "Working… this can take up to a minute"
    );

    await act(async () => {
      vi.advanceTimersByTime(4000);
    });
    expect(getSuiteGeneration).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(1000);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(getSuiteGeneration).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("gen-status-badge")).toHaveTextContent("done");

    await act(async () => {
      vi.advanceTimersByTime(10000);
    });
    expect(getSuiteGeneration).toHaveBeenCalledTimes(2);
  });
});
