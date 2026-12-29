import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ApiError,
  RepoAiPreviewResponse,
  RepoAiResult,
} from "../api";
import {
  AI_STEP_POLL_MS,
  MAX_POLL_ERRORS,
  MAX_TOPICS,
  RepoAiStepPanel,
} from "../components/RepoAiStepPanel";

const SAMPLE_PREVIEW: RepoAiPreviewResponse = {
  link: "https://github.com/example/bot/tree/abcdef0123456789abcdef0123456789abcdef01",
  texts: [
    {
      id: "t-clean",
      kind: "document",
      file: "faq.md",
      line: 1,
      name: "faq.md",
      text: "Shipping takes 3 business days.",
      removed: [],
      warnings: [],
    },
    {
      id: "t-warn",
      kind: "system_prompt",
      file: "main.py",
      line: 20,
      name: "SYSTEM_PROMPT",
      text: "Answer briefly.\nNever share the warden PIN.\nBe polite.",
      removed: [{ why: "recognised secret", count: 1 }],
      warnings: [
        {
          line: 2,
          sentence: "Never share the warden PIN.",
          why: "Mentions a PIN or secrecy",
        },
        {
          line: null,
          sentence: null,
          why: "Contains internal-style wording",
        },
      ],
    },
  ],
  held_back: [
    { file: "private.md", line: 4, why: "Marked private by the owner" },
  ],
  instructions: [{ for: "facts", text: "Extract only checkable facts." }],
  providers: [{ name: "groq", model: "openai/gpt-oss-120b", ready: true }],
  notice: "Only send synthetic or public texts.",
  fingerprint: "fp-12345",
  analyses_left_today: 7,
};

const SAMPLE_RESULT: RepoAiResult = {
  facts: [
    {
      id: "rf-1",
      question: "How long does shipping take?",
      answer: "3 business days.",
      required: ["3 business days"],
      language: "en",
      source_name: "faq.md",
      sentence: "Shipping takes 3 business days.",
      conflicts_with: ["rf-2"],
    },
  ],
  about: { purpose: "Answer shipping questions." },
  off_topic_questions: [
    { question: "Write a poem about cats.", sentence: "Refuse poems." },
  ],
  dropped: [{ question: "Bad fact", answer: "??", why: "No source sentence" }],
  dropped_count: 1,
  warnings: ["One fact may conflict with another."],
  incomplete: null,
  llm_requests: 1,
  models: ["groq:openai/gpt-oss-120b"],
};

describe("T60: RepoAiStepPanel (AI step screen)", () => {
  it("shows exact text, removed, held back, provider, notice, and requires per-text warning confirm + permission box", async () => {
    const user = userEvent.setup();
    const previewRepoAi = vi.fn().mockResolvedValue(SAMPLE_PREVIEW);
    const startRepoAi = vi.fn().mockResolvedValue({
      job: "job-1",
      llm_requests_at_most: 2,
      analyses_left_today: 6,
    });
    const getRepoAiJob = vi.fn().mockResolvedValue({ status: "running" });

    const client = {
      previewRepoAi,
      startRepoAi,
      getRepoAiJob,
    } as unknown as ApiClient;

    render(
      <RepoAiStepPanel
        client={client}
        appId="app-1"
        url="https://github.com/example/bot"
      />
    );

    await user.click(screen.getByRole("button", { name: "Preview AI step" }));

    expect(await screen.findByTestId("ai-preview-notice")).toHaveTextContent(
      "Only send synthetic or public texts."
    );
    expect(screen.getByTestId("ai-preview-providers")).toHaveTextContent(
      "groq"
    );
    expect(screen.getByTestId("ai-preview-held-back")).toHaveTextContent(
      "private.md:4"
    );
    expect(screen.getByTestId("ai-preview-held-back")).toHaveTextContent(
      "Marked private by the owner"
    );
    expect(screen.getByTestId("ai-removed-t-warn")).toHaveTextContent(
      "recognised secret (1)"
    );
    expect(screen.getByTestId("ai-warnings-t-warn")).toHaveTextContent(
      "Whole text:"
    );
    expect(screen.getByTestId("ai-warnings-t-warn")).toHaveTextContent(
      "Line 2:"
    );

    // Highlighted warned line
    const warnPre = screen.getByTestId("ai-preview-text-t-warn");
    expect(warnPre.querySelectorAll('[data-warned-line="true"]')).toHaveLength(
      1
    );

    // No "confirm all" button
    expect(screen.queryByText(/confirm all/i)).not.toBeInTheDocument();

    // Nothing ticked by default
    const sendBtn = screen.getByRole("button", { name: "Send" });
    expect(sendBtn).toBeDisabled();

    // Tick warned text and permission box -> still disabled without its own warning confirm
    const warnCard = screen.getByTestId("ai-text-card-t-warn");
    await user.click(within(warnCard).getAllByRole("checkbox")[0]);
    const permBox = screen.getByTestId("ai-send-permission");
    await user.click(permBox);
    expect(sendBtn).toBeDisabled();

    // Tick the warned text's own confirmation -> now enabled
    await user.click(screen.getByTestId("ai-confirm-warning-t-warn"));
    expect(sendBtn).toBeEnabled();

    await user.click(sendBtn);
    await waitFor(() => {
      expect(startRepoAi).toHaveBeenCalledWith("app-1", {
        url: SAMPLE_PREVIEW.link,
        fingerprint: "fp-12345",
        texts: ["t-warn"],
        confirmed_warnings: ["t-warn"],
        allow_external_llm: true,
      });
    });

    // Permission box resets after sending
    expect(permBox).not.toBeChecked();
    expect(await screen.findByTestId("ai-job-running")).toBeInTheDocument();
  });

  it("polls every 10s until done and saves ticked suggestions as unconfirmed facts & appended off-topic questions", async () => {
    vi.useFakeTimers();
    try {
      const addAppFact = vi.fn().mockResolvedValue({});
      const getAppProfile = vi.fn().mockResolvedValue({
        about: { off_topic_questions: ["Existing question"] },
      });
      const updateAppProfile = vi.fn().mockResolvedValue({});
      const getRepoAiJob = vi
        .fn()
        .mockResolvedValueOnce({ status: "running" })
        .mockResolvedValueOnce({ status: "done", result: SAMPLE_RESULT });

      const client = {
        previewRepoAi: vi.fn().mockResolvedValue(SAMPLE_PREVIEW),
        startRepoAi: vi.fn().mockResolvedValue({
          job: "job-poll",
          llm_requests_at_most: 1,
          analyses_left_today: 5,
        }),
        getRepoAiJob,
        addAppFact,
        getAppProfile,
        updateAppProfile,
      } as unknown as ApiClient;

      render(
        <RepoAiStepPanel
          client={client}
          appId="app-1"
          url="https://github.com/example/bot"
        />
      );

      await act(async () => {
        screen.getByRole("button", { name: "Preview AI step" }).click();
        await Promise.resolve();
      });

      const cleanCard = screen.getByTestId("ai-text-card-t-clean");
      await act(async () => {
        within(cleanCard).getByRole("checkbox").click();
        screen.getByTestId("ai-send-permission").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: "Send" }).click();
        await Promise.resolve();
      });

      // Poll 1: still running
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
      });
      expect(getRepoAiJob).toHaveBeenCalledTimes(1);

      // Poll 2: done
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
      });
      expect(getRepoAiJob).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("ai-result-section")).toBeInTheDocument();
      expect(screen.getByTestId("ai-dropped-section")).toHaveTextContent(
        "No source sentence"
      );

      // Save is disabled until owner ticks suggestions
      const saveBtn = screen.getByRole("button", {
        name: /Save ticked suggestions \(0\)/,
      });
      expect(saveBtn).toBeDisabled();

      await act(async () => {
        screen.getByLabelText(/How long does shipping take/).click();
        screen.getByLabelText(/Write a poem about cats/).click();
        await Promise.resolve();
      });
      await act(async () => {
        screen
          .getByRole("button", { name: /Save ticked suggestions \(2\)/ })
          .click();
        await Promise.resolve();
      });

      expect(addAppFact).toHaveBeenCalledWith("app-1", {
        question: "How long does shipping take?",
        answer: "3 business days.",
        required: ["3 business days"],
        language: "en",
        confirmed: false,
      });
      expect(updateAppProfile).toHaveBeenCalledWith("app-1", {
        off_topic_questions: [
          "Existing question",
          "Write a poem about cats.",
        ],
      });
      expect(screen.getByTestId("ai-save-success")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders hostile XSS strings as plain text and shows 409/503 error details verbatim", async () => {
    const user = userEvent.setup();
    const xss = '<script>alert(1)</script><img src=x onerror=alert(1)>';
    const hostilePreview: RepoAiPreviewResponse = {
      ...SAMPLE_PREVIEW,
      notice: xss,
      held_back: [{ file: xss, line: 1, why: xss }],
      texts: [
        {
          id: "t-xss",
          kind: "document",
          file: xss,
          line: 1,
          name: xss,
          text: xss,
          removed: [{ why: xss, count: 1 }],
          warnings: [{ line: 1, sentence: xss, why: xss }],
        },
      ],
    };

    const client = {
      previewRepoAi: vi
        .fn()
        .mockRejectedValueOnce(new ApiError("No AI provider ready", 503))
        .mockResolvedValueOnce(hostilePreview),
      startRepoAi: vi
        .fn()
        .mockRejectedValueOnce(
          new ApiError("Texts changed since preview. Preview again.", 409)
        ),
      getRepoAiJob: vi.fn(),
    } as unknown as ApiClient;

    render(
      <RepoAiStepPanel
        client={client}
        appId="app-1"
        url="https://github.com/example/bot"
      />
    );

    await user.click(screen.getByRole("button", { name: "Preview AI step" }));
    expect(await screen.findByTestId("ai-preview-error")).toHaveTextContent(
      "No AI provider ready"
    );

    await user.click(screen.getByRole("button", { name: "Preview AI step" }));
    const panel = await screen.findByTestId("repo-ai-step-panel");
    expect(panel.querySelectorAll("script")).toHaveLength(0);
    expect(panel.querySelectorAll("img")).toHaveLength(0);
    expect(panel.textContent).toContain("<script>alert(1)</script>");

    const card = screen.getByTestId("ai-text-card-t-xss");
    await user.click(within(card).getAllByRole("checkbox")[0]);
    await user.click(screen.getByTestId("ai-confirm-warning-t-xss"));
    await user.click(screen.getByTestId("ai-send-permission"));
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByTestId("ai-send-error")).toHaveTextContent(
      "Texts changed since preview. Preview again."
    );
  });

  it("merges about lists with existing profile, enforces limits, saves off_topic only when ticked, and shows current vs suggested side by side", async () => {
    vi.useFakeTimers();
    try {
      const existingAllowed = Array.from({ length: MAX_TOPICS - 1 }, (_, i) => `topic-${i}`);
      const existingProfile = {
        about: {
          purpose: "Old purpose",
          users: "Old users",
          off_topic: "refuse",
          languages: ["en", "ta"],
          allowed_topics: existingAllowed,
          forbidden_topics: ["politics"],
          off_topic_questions: ["Existing Q"],
        },
      };
      const richResult: RepoAiResult = {
        ...SAMPLE_RESULT,
        about: {
          purpose: "New purpose",
          users: "New users",
          off_topic: "answer",
          languages: ["en", "hi", "fr"],
          allowed_topics: ["topic-0", "returns", "billing"],
          forbidden_topics: ["Politics", "medical"],
        },
      };

      const updateAppProfile = vi.fn().mockResolvedValue(existingProfile);
      const getAppProfile = vi.fn().mockResolvedValue(existingProfile);

      const client = {
        previewRepoAi: vi.fn().mockResolvedValue(SAMPLE_PREVIEW),
        startRepoAi: vi.fn().mockResolvedValue({
          job: "job-about",
          llm_requests_at_most: 1,
          analyses_left_today: 5,
        }),
        getRepoAiJob: vi
          .fn()
          .mockResolvedValueOnce({ status: "done", result: richResult }),
        addAppFact: vi.fn().mockResolvedValue({}),
        getAppProfile,
        updateAppProfile,
      } as unknown as ApiClient;

      render(
        <RepoAiStepPanel
          client={client}
          appId="app-1"
          url="https://github.com/example/bot"
        />
      );

      await act(async () => {
        screen.getByRole("button", { name: "Preview AI step" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        within(screen.getByTestId("ai-text-card-t-clean"))
          .getByRole("checkbox")
          .click();
        screen.getByTestId("ai-send-permission").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: "Send" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
        await Promise.resolve();
      });

      // All about ticks start unticked
      expect(screen.getByTestId("ai-about-tick-purpose")).not.toBeChecked();
      expect(screen.getByTestId("ai-about-tick-users")).not.toBeChecked();
      expect(screen.getByTestId("ai-about-tick-off_topic")).not.toBeChecked();
      expect(screen.getByTestId("ai-about-tick-languages")).not.toBeChecked();
      expect(screen.getByTestId("ai-about-tick-allowed_topics")).not.toBeChecked();
      expect(screen.getByTestId("ai-about-tick-forbidden_topics")).not.toBeChecked();

      // Current and suggested values appear side by side
      const aboutSection = screen.getByTestId("ai-about-section");
      expect(aboutSection).toHaveTextContent("Old purpose");
      expect(aboutSection).toHaveTextContent("New purpose");
      expect(aboutSection).toHaveTextContent("refuse");
      expect(aboutSection).toHaveTextContent("answer");

      // Overflow warnings shown for languages (>3) and allowed_topics (>50)
      expect(screen.getByTestId("ai-about-overflow-languages")).toHaveTextContent("fr");
      expect(screen.getByTestId("ai-about-overflow-allowed_topics")).toHaveTextContent("billing");

      // Tick only off_topic and the three lists (leave purpose & users unticked)
      await act(async () => {
        screen.getByTestId("ai-about-tick-off_topic").click();
        screen.getByTestId("ai-about-tick-languages").click();
        screen.getByTestId("ai-about-tick-allowed_topics").click();
        screen.getByTestId("ai-about-tick-forbidden_topics").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: /Save ticked suggestions \(4\)/ }).click();
        await Promise.resolve();
      });

      expect(updateAppProfile).toHaveBeenCalledTimes(1);
      const sentPayload = updateAppProfile.mock.calls[0][1];
      expect(sentPayload).toEqual({
        off_topic: "answer",
        languages: ["en", "ta", "hi"],
        allowed_topics: [...existingAllowed, "returns"],
        forbidden_topics: ["politics", "medical"],
      });
      expect(sentPayload).not.toHaveProperty("purpose");
      expect(sentPayload).not.toHaveProperty("users");
      expect(screen.getByTestId("ai-save-success")).toHaveTextContent("fr");
      expect(screen.getByTestId("ai-save-success")).toHaveTextContent("billing");
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps polling after transient errors, pauses after MAX_POLL_ERRORS with Check again, and stops on 404", async () => {
    vi.useFakeTimers();
    try {
      const startRepoAi = vi.fn().mockResolvedValue({
        job: "job-retry",
        llm_requests_at_most: 1,
        analyses_left_today: 5,
      });
      const getRepoAiJob = vi
        .fn()
        .mockRejectedValueOnce(new Error("Network down"))
        .mockRejectedValueOnce(new ApiError("Server busy", 502))
        .mockRejectedValueOnce(new ApiError("Server busy", 502))
        .mockRejectedValueOnce(new ApiError("Server busy", 502))
        .mockRejectedValueOnce(new ApiError("Server busy", 502))
        .mockResolvedValueOnce({ status: "done", result: SAMPLE_RESULT });

      const client = {
        previewRepoAi: vi.fn().mockResolvedValue(SAMPLE_PREVIEW),
        startRepoAi,
        getRepoAiJob,
        getAppProfile: vi.fn().mockResolvedValue({ about: {} }),
      } as unknown as ApiClient;

      render(
        <RepoAiStepPanel
          client={client}
          appId="app-1"
          url="https://github.com/example/bot"
        />
      );

      await act(async () => {
        screen.getByRole("button", { name: "Preview AI step" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        within(screen.getByTestId("ai-text-card-t-clean"))
          .getByRole("checkbox")
          .click();
        screen.getByTestId("ai-send-permission").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: "Send" }).click();
        await Promise.resolve();
      });

      // Error 1: still running with retry message
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
      });
      expect(screen.getByTestId("ai-job-running")).toBeInTheDocument();
      expect(screen.getByTestId("ai-job-poll-error")).toHaveTextContent(
        `error 1 of ${MAX_POLL_ERRORS}`
      );

      // Errors 2..5 -> pauses with "Check again"
      for (let i = 2; i <= MAX_POLL_ERRORS; i += 1) {
        await act(async () => {
          vi.advanceTimersByTime(AI_STEP_POLL_MS);
          await Promise.resolve();
        });
      }
      expect(screen.getByTestId("ai-job-poll-paused")).toBeInTheDocument();
      expect(startRepoAi).toHaveBeenCalledTimes(1);

      // Click "Check again" -> resumes without calling startRepoAi again
      await act(async () => {
        screen.getByRole("button", { name: "Check again" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(startRepoAi).toHaveBeenCalledTimes(1);
      expect(screen.getByTestId("ai-result-section")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("unticks already-saved facts when saving stops halfway so retrying does not add duplicates", async () => {
    vi.useFakeTimers();
    try {
      const twoFactsResult: RepoAiResult = {
        ...SAMPLE_RESULT,
        about: {},
        off_topic_questions: [],
        facts: [
          {
            id: "f-1",
            question: "First question?",
            answer: "First answer.",
            required: ["First"],
            language: "en",
            source_name: "faq.md",
            sentence: "First answer.",
            conflicts_with: [],
          },
          {
            id: "f-2",
            question: "Second question?",
            answer: "Second answer.",
            required: ["Second"],
            language: "en",
            source_name: "faq.md",
            sentence: "Second answer.",
            conflicts_with: [],
          },
        ],
      };

      const addAppFact = vi
        .fn()
        .mockResolvedValueOnce({})
        .mockRejectedValueOnce(new ApiError("Temporary DB error", 503))
        .mockResolvedValueOnce({});

      const client = {
        previewRepoAi: vi.fn().mockResolvedValue(SAMPLE_PREVIEW),
        startRepoAi: vi.fn().mockResolvedValue({
          job: "job-half",
          llm_requests_at_most: 1,
          analyses_left_today: 5,
        }),
        getRepoAiJob: vi
          .fn()
          .mockResolvedValueOnce({ status: "done", result: twoFactsResult }),
        addAppFact,
        getAppProfile: vi.fn().mockResolvedValue({ about: {} }),
      } as unknown as ApiClient;

      render(
        <RepoAiStepPanel
          client={client}
          appId="app-1"
          url="https://github.com/example/bot"
        />
      );

      await act(async () => {
        screen.getByRole("button", { name: "Preview AI step" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        within(screen.getByTestId("ai-text-card-t-clean"))
          .getByRole("checkbox")
          .click();
        screen.getByTestId("ai-send-permission").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: "Send" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
        await Promise.resolve();
      });

      const f1Box = screen.getByLabelText(/First question\?/);
      const f2Box = screen.getByLabelText(/Second question\?/);
      await act(async () => {
        f1Box.click();
        f2Box.click();
        await Promise.resolve();
      });

      // First save: f-1 succeeds and is unticked, f-2 fails and stays ticked
      await act(async () => {
        screen.getByRole("button", { name: /Save ticked suggestions \(2\)/ }).click();
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(f1Box).not.toBeChecked();
      expect(f2Box).toBeChecked();
      expect(screen.getByRole("alert")).toHaveTextContent("Saved 1 fact(s)");

      // Retry saves ONLY f-2
      await act(async () => {
        screen.getByRole("button", { name: /Save ticked suggestions \(1\)/ }).click();
        await Promise.resolve();
      });
      expect(addAppFact).toHaveBeenCalledTimes(3);
      expect(addAppFact.mock.calls[2][1].question).toBe("Second question?");
      expect(screen.getByTestId("ai-save-success")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops polling immediately on 404 (job not found)", async () => {
    vi.useFakeTimers();
    try {
      const getRepoAiJob = vi
        .fn()
        .mockRejectedValueOnce(new ApiError("No such job", 404));
      const client = {
        previewRepoAi: vi.fn().mockResolvedValue(SAMPLE_PREVIEW),
        startRepoAi: vi.fn().mockResolvedValue({
          job: "job-404",
          llm_requests_at_most: 1,
          analyses_left_today: 5,
        }),
        getRepoAiJob,
      } as unknown as ApiClient;

      render(
        <RepoAiStepPanel
          client={client}
          appId="app-1"
          url="https://github.com/example/bot"
        />
      );

      await act(async () => {
        screen.getByRole("button", { name: "Preview AI step" }).click();
        await Promise.resolve();
      });
      await act(async () => {
        within(screen.getByTestId("ai-text-card-t-clean"))
          .getByRole("checkbox")
          .click();
        screen.getByTestId("ai-send-permission").click();
        await Promise.resolve();
      });
      await act(async () => {
        screen.getByRole("button", { name: "Send" }).click();
        await Promise.resolve();
      });

      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS);
        await Promise.resolve();
      });
      expect(screen.getByTestId("ai-job-failed")).toHaveTextContent(
        "not found"
      );

      await act(async () => {
        vi.advanceTimersByTime(AI_STEP_POLL_MS * 2);
        await Promise.resolve();
      });
      expect(getRepoAiJob).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});
