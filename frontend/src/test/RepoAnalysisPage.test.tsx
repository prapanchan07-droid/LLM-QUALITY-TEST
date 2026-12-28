import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ApiError,
  AppListItem,
  RepoAnalysisResponse,
} from "../api";
import { App } from "../App";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";

const SAMPLE_APPS: AppListItem[] = [
  { id: "app-1", name: "College Bot", created_at: "2026-12-28T10:00:00Z" },
];

const SAMPLE_ANALYSIS: RepoAnalysisResponse = {
  repository: {
    owner: "prapanchan07-droid",
    repo: "LLM-QUALITY-TEST",
    ref: "main",
    commit: "4a5e06d0de4d1ae0d93ea724d4fde9493b9ef552",
    folder: "demo_apps/college_bot",
  },
  files: { in_folder: 6, read: 5 },
  secrets: [{ kind: "api_key_assignment", file: "config.py", line: 10 }],
  libraries: [{ name: "fastapi", file: "requirements.txt" }],
  services: [{ name: "groq", file: "main.py" }],
  prompts: [
    {
      file: "main.py",
      line: 30,
      name: "SYSTEM_PROMPT",
      characters: 450,
      built_in_code: false,
      also: [{ file: "main.py", line: 199, name: "build_system_prompt" }],
    },
  ],
  private_phrases: [{ phrase: "NIT-INTERNAL…", file: "facts.md", line: 99 }],
  private_unclear: [{ file: "main.py", line: 38 }],
  private_sections: [{ file: "facts.md", line: 95, last_line: 105 }],
  settings: [
    {
      setting: "model",
      value: "openai/gpt-oss-120b",
      file: "main.py",
      line: 24,
    },
  ],
  tools: [
    {
      name: "cancel_booking",
      file: "tools.py",
      line: 15,
      changes: true,
      asks_first: false,
    },
  ],
  documents: [
    {
      file: "facts.md",
      bytes: 27489,
      not_to_send: "Contains a private section",
    },
  ],
  documents_not_listed: 2,
  routes: [
    {
      file: "main.py",
      line: 250,
      method: "POST",
      path: "/chat",
      body_field: "message",
      reply_path: "reply",
    },
  ],
  concerns: [
    {
      check: "A tool that changes data may not ask for confirmation first.",
      file: "tools.py",
      line: 15,
    },
  ],
  not_read: {
    complete: false,
    could_not_be_checked: ["notes.bin"],
    skipped: [{ reason: "binary file", files: 1, examples: ["notes.bin"] }],
  },
  not_done: [
    "Does not run or install anything in the repository.",
    "Does not call any AI model.",
  ],
  analyses_left_today: 8,
};

describe("T57: Repository analysis screen", () => {
  it("renders warnings first, then findings, and always shows not_read and not_done", async () => {
    const user = userEvent.setup();
    const analyseRepository = vi.fn().mockResolvedValue(SAMPLE_ANALYSIS);
    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      analyseRepository,
    } as unknown as ApiClient;

    render(<RepoAnalysisPage client={client} />);
    await waitFor(() => {
      expect(screen.getByLabelText("GitHub repository URL")).toBeEnabled();
    });

    await user.type(
      screen.getByLabelText("GitHub repository URL"),
      "https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/tree/main/demo_apps/college_bot"
    );
    await user.click(
      screen.getByRole("button", { name: "Analyze repository" })
    );

    const result = await screen.findByTestId("repo-analysis-result");
    const warnings = screen.getByTestId("repo-warnings-first");
    const libraries = screen.getByTestId("repo-libraries-section");
    const notRead = screen.getByTestId("repo-not-read-section");
    const notDone = screen.getByTestId("repo-not-done-section");

    // Warnings (secrets + concerns) appear before libraries
    expect(
      warnings.compareDocumentPosition(libraries) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      libraries.compareDocumentPosition(notRead) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      notRead.compareDocumentPosition(notDone) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    expect(screen.getByTestId("repo-incomplete-banner")).toBeInTheDocument();
    expect(result).toHaveTextContent("api_key_assignment");
    expect(result).toHaveTextContent("notes.bin");
    expect(result).toHaveTextContent(
      "Does not run or install anything in the repository."
    );
    expect(result).toHaveTextContent("Analyses left today: 8");
    // Only the safe GitHub link is built from owner/repo
    const links = result.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute(
      "href",
      "https://github.com/prapanchan07-droid/LLM-QUALITY-TEST"
    );
  });

  it("shows 429 rate-limit error with retry_at in local time, and disables button while running", async () => {
    const user = userEvent.setup();
    let rejectPromise!: (err: unknown) => void;
    const pending = new Promise<RepoAnalysisResponse>((_res, rej) => {
      rejectPromise = rej;
    });
    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      analyseRepository: vi.fn().mockReturnValue(pending),
    } as unknown as ApiClient;

    render(<RepoAnalysisPage client={client} />);
    await waitFor(() => {
      expect(screen.getByLabelText("GitHub repository URL")).toBeEnabled();
    });

    await user.type(
      screen.getByLabelText("GitHub repository URL"),
      "https://github.com/example/repo"
    );
    await user.click(
      screen.getByRole("button", { name: "Analyze repository" })
    );

    expect(screen.getByRole("button", { name: "Analyzing…" })).toBeDisabled();
    expect(screen.getByTestId("repo-analysis-loading")).toBeInTheDocument();

    rejectPromise(
      new ApiError(
        "10 analyses in 24 hours are used up.",
        429,
        "2026-12-28T13:52:00Z"
      )
    );

    expect(await screen.findByTestId("repo-analysis-error")).toHaveTextContent(
      "10 analyses in 24 hours are used up."
    );
    expect(screen.getByTestId("repo-analysis-retry-at")).toHaveTextContent(
      /Try again after:/
    );
  });

  it("renders hostile strings strictly as plain text with no scripts, images, or javascript links", async () => {
    const user = userEvent.setup();
    const xss = '<script>alert(1)</script><img src=x onerror=alert(1)>';
    const hostile: RepoAnalysisResponse = {
      ...SAMPLE_ANALYSIS,
      secrets: [{ kind: xss, file: `javascript:alert(1)/${xss}`, line: 1 }],
      concerns: [{ check: xss, file: xss, line: 2 }],
      prompts: [
        {
          file: xss,
          line: 3,
          name: xss,
          characters: null,
          built_in_code: true,
          also: [],
        },
      ],
      private_phrases: [{ phrase: `${xss}…`, file: xss, line: 4 }],
      documents: [{ file: xss, bytes: 100, not_to_send: xss }],
      routes: [
        {
          file: xss,
          line: 5,
          method: "POST",
          path: `javascript:alert(1)`,
          body_field: xss,
          reply_path: xss,
        },
      ],
      not_read: {
        complete: true,
        could_not_be_checked: [xss],
        skipped: [{ reason: xss, files: 1, examples: [xss] }],
      },
      not_done: [xss],
    };

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      analyseRepository: vi.fn().mockResolvedValue(hostile),
    } as unknown as ApiClient;

    render(<RepoAnalysisPage client={client} />);
    await waitFor(() => {
      expect(screen.getByLabelText("GitHub repository URL")).toBeEnabled();
    });
    await user.type(
      screen.getByLabelText("GitHub repository URL"),
      "https://github.com/example/hostile"
    );
    await user.click(
      screen.getByRole("button", { name: "Analyze repository" })
    );

    const result = await screen.findByTestId("repo-analysis-result");
    expect(result.querySelectorAll("script")).toHaveLength(0);
    expect(result.querySelectorAll("img")).toHaveLength(0);
    const links = Array.from(result.querySelectorAll("a"));
    expect(links.every((a) => !a.getAttribute("href")?.startsWith("javascript:"))).toBe(true);
    expect(result.textContent).toContain("<script>alert(1)</script>");
    expect(result.textContent).toContain("built in code");
  });

  it("hides Repo analysis nav button when operator is false", async () => {
    const client = {
      getMe: vi.fn().mockResolvedValue({
        user_id: "user-1",
        operator: false,
        sign_in: true,
      }),
      listRuns: vi.fn().mockResolvedValue([]),
      listApps: vi.fn().mockResolvedValue([]),
    } as unknown as ApiClient;

    render(<App client={client} mockMode={false} supabaseClient={null} />);
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Sign out" })
      ).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: "Repo analysis" })
    ).not.toBeInTheDocument();
  });
});
