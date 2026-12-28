import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  ApiClient,
  ApiError,
  AppListItem,
  RepoAnalysisResponse,
  RepoTakeResponse,
} from "../api";
import { RepoAnalysisPage } from "../components/RepoAnalysisPage";

const SAMPLE_APPS: AppListItem[] = [
  { id: "app-1", name: "Acme Bot", created_at: "2026-12-28T10:00:00Z" },
];

const SAMPLE_WITH_SUGGESTIONS: RepoAnalysisResponse = {
  repository: {
    owner: "example",
    repo: "bot",
    ref: "main",
    commit: "abcdef0123456789abcdef0123456789abcdef01",
    folder: "",
  },
  files: { in_folder: 4, read: 4 },
  secrets: [],
  libraries: [{ name: "fastapi", file: "requirements.txt" }],
  services: [{ name: "groq", file: "main.py" }],
  prompts: [],
  private_phrases: [{ phrase: "SECRET-CODE…", file: "facts.md", line: 42 }],
  private_unclear: [],
  private_sections: [],
  settings: [],
  tools: [],
  documents: [],
  documents_not_listed: 0,
  routes: [],
  concerns: [],
  not_read: { complete: true, could_not_be_checked: [], skipped: [] },
  not_done: ["Does not call any AI model."],
  analyses_left_today: 8,
  suggestions: {
    link: "https://github.com/example/bot/tree/abcdef0123456789abcdef0123456789abcdef01",
    facts: [
      {
        key: "f-same",
        file: "facts.md",
        question: "Hours?",
        answer: "9am-5pm",
        required: ["9am-5pm"],
        language: "en",
        status: "same",
        current: {
          id: "curr-same",
          question: "Hours?",
          answer: "9am-5pm",
          required: ["9am-5pm"],
          confirmed: true,
        },
      },
      {
        key: "f-diff",
        file: "facts.md",
        question: "Refund window?",
        answer: "30 days",
        required: ["30 days"],
        language: "en",
        status: "differs",
        current: {
          id: "curr-diff",
          question: "Refund window?",
          answer: "14 days",
          required: ["14 days"],
          confirmed: true,
        },
      },
      {
        key: "f-new",
        file: "facts.md",
        question: "Free shipping?",
        answer: "Over $50",
        required: ["$50"],
        language: "en",
        status: "new",
        current: null,
      },
    ],
    off_topic_questions: [
      { key: "ot-1", file: "facts.md", text: "Cake recipe | bake", in_profile: false },
    ],
    documents_without_facts: [
      { file: "README.md", why: "Not written as Q/A facts." },
    ],
    tools: [
      {
        name: "cancel_booking",
        changes: true,
        asks_first: false,
        in_profile: false,
      },
    ],
    connection: {
      current: {
        message_field: "msg",
        reply_path: "answer",
        own_template: true,
      },
      choices: [
        {
          key: "c-chat",
          method: "POST",
          path: "/chat",
          file: "main.py",
          line: 80,
          message_field: "message",
          reply_path: "reply",
        },
      ],
    },
  },
};

describe("T58: Take selected repository findings over", () => {
  it("shows recognised-only heading, private reminder, side-by-side diffs, confirms, saves, and offers manual connection test & draft agent pack upload", async () => {
    const user = userEvent.setup();
    const takeResp: RepoTakeResponse = {
      saved: {
        facts_added: 1,
        facts_replaced: 1,
        tools_added: ["cancel_booking"],
        off_topic_questions_added: 1,
        connection: { reply_path: { old: "answer", new: "reply" } },
      },
      agent_pack: {
        name: "Draft pack",
        actions: ["cancel_booking"],
        cases: [{ message: "EDIT THIS: cancel BK-1", tools: [{ name: "cancel_booking" }] }],
      },
      analyses_left_today: 7,
    };
    const takeRepoFindings = vi.fn().mockResolvedValue(takeResp);
    const testAppConnection = vi.fn().mockResolvedValue({
      ok: true,
      problem: null,
      message: "Connected OK",
      http_status: 200,
      latency_ms: 95,
      reply: "Hi",
      fields: [],
      answer: null,
    });
    const createAgentSuite = vi
      .fn()
      .mockResolvedValue({ suite_id: "suite-agent-1", cases: 1 });

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      analyseRepository: vi.fn().mockResolvedValue(SAMPLE_WITH_SUGGESTIONS),
      takeRepoFindings,
      testAppConnection,
      createAgentSuite,
    } as unknown as ApiClient;

    render(<RepoAnalysisPage client={client} />);
    await waitFor(() => {
      expect(screen.getByLabelText("GitHub repository URL")).toBeEnabled();
    });
    await user.type(
      screen.getByLabelText("GitHub repository URL"),
      "https://github.com/example/bot"
    );
    await user.click(
      screen.getByRole("button", { name: "Analyze repository" })
    );

    await screen.findByTestId("repo-take-panel");
    expect(
      screen.getByRole("heading", { name: /Libraries used \(recognised only\)/ })
    ).toBeInTheDocument();
    expect(screen.getByTestId("repo-take-private-reminder")).toHaveTextContent(
      /Type the private texts on the Profile screen/i
    );
    expect(screen.getByTestId("own-template-note")).toHaveTextContent(
      /only the reply path changes/i
    );

    // Nothing is picked beforehand; button starts disabled
    const reviewBtn = screen.getByRole("button", {
      name: /Review & save selected \(0\)/,
    });
    expect(reviewBtn).toBeDisabled();

    // Old and new side by side for differing fact
    const diffBox = screen.getByTestId("take-fact-diff-f-diff");
    expect(diffBox).toHaveTextContent("14 days");
    expect(diffBox).toHaveTextContent("30 days");

    // Pick differing fact, new fact, off-topic, tool, agent pack, and connection choice
    const diffCheck = within(screen.getByTestId("take-fact-f-diff")).getByRole(
      "checkbox"
    );
    await user.click(diffCheck);
    await user.click(
      within(screen.getByTestId("take-fact-f-new")).getByRole("checkbox")
    );
    await user.click(screen.getByLabelText(/Cake recipe/));
    await user.click(screen.getByLabelText(/cancel_booking/));
    await user.click(screen.getByLabelText(/Include in draft agent pack/));
    await user.click(screen.getByLabelText(/POST \/chat/));

    // Connection diff shows only reply_path because own_template is true
    expect(screen.getByTestId("connection-diff")).toHaveTextContent("answer");
    expect(screen.getByTestId("connection-diff")).toHaveTextContent("reply");

    await user.click(
      screen.getByRole("button", { name: /Review & save selected \(6\)/ })
    );
    expect(takeRepoFindings).not.toHaveBeenCalled();

    const confirmBox = screen.getByTestId("repo-take-confirm");
    await user.click(
      within(confirmBox).getByRole("button", { name: "Confirm and save" })
    );

    await waitFor(() => {
      expect(takeRepoFindings).toHaveBeenCalledWith("app-1", {
        url: SAMPLE_WITH_SUGGESTIONS.suggestions!.link,
        confirmed: true,
        facts: [
          { key: "f-diff", replaces: "curr-diff", old_answer: "14 days" },
          { key: "f-new" },
        ],
        off_topic_questions: ["ot-1"],
        tools: ["cancel_booking"],
        connection: {
          key: "c-chat",
          old_message_field: "msg",
          old_reply_path: "answer",
        },
        agent_pack: ["cancel_booking"],
      });
    });

    // Saved summary; connection test is NOT run automatically
    expect(await screen.findByTestId("repo-take-saved")).toBeInTheDocument();
    expect(testAppConnection).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Test connection" }));
    expect(
      await screen.findByTestId("repo-take-conn-result")
    ).toHaveTextContent("Connection OK");

    // Draft agent pack is editable and uploads on button click
    const packArea = screen.getByLabelText("Draft agent pack");
    expect(packArea).toHaveValue(JSON.stringify(takeResp.agent_pack, null, 2));
    await user.click(
      screen.getByRole("button", { name: "Create agent suite" })
    );
    expect(createAgentSuite).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/suite-agent-1/)).toBeInTheDocument();
  });

  it("handles 409 conflict with rerun button and renders hostile strings as plain text", async () => {
    const user = userEvent.setup();
    const xss = '<script>alert(1)</script><img src=x onerror=alert(1)>';
    const hostileAnalysis: RepoAnalysisResponse = {
      ...SAMPLE_WITH_SUGGESTIONS,
      suggestions: {
        ...SAMPLE_WITH_SUGGESTIONS.suggestions!,
        facts: [
          {
            key: "f-xss",
            file: xss,
            question: xss,
            answer: xss,
            required: [xss],
            language: "en",
            status: "new",
            current: null,
          },
        ],
        off_topic_questions: [],
        documents_without_facts: [],
        tools: [],
        connection: {
          current: {
            message_field: null,
            reply_path: null,
            own_template: false,
          },
          choices: [],
        },
      },
    };
    const analyseRepository = vi.fn().mockResolvedValue(hostileAnalysis);
    const takeRepoFindings = vi
      .fn()
      .mockRejectedValue(
        new ApiError("What is saved has changed. Run analysis again.", 409)
      );

    const client = {
      listApps: vi.fn().mockResolvedValue(SAMPLE_APPS),
      listAppSuites: vi.fn().mockResolvedValue([]),
      analyseRepository,
      takeRepoFindings,
    } as unknown as ApiClient;

    render(<RepoAnalysisPage client={client} />);
    await waitFor(() => {
      expect(screen.getByLabelText("GitHub repository URL")).toBeEnabled();
    });
    await user.type(
      screen.getByLabelText("GitHub repository URL"),
      "https://github.com/example/bot"
    );
    await user.click(
      screen.getByRole("button", { name: "Analyze repository" })
    );

    const panel = await screen.findByTestId("repo-take-panel");
    expect(panel.querySelectorAll("script")).toHaveLength(0);
    expect(panel.querySelectorAll("img")).toHaveLength(0);
    expect(panel.textContent).toContain("<script>alert(1)</script>");

    await user.click(
      within(screen.getByTestId("take-fact-f-xss")).getByRole("checkbox")
    );
    await user.click(
      screen.getByRole("button", { name: /Review & save selected \(1\)/ })
    );
    await user.click(
      screen.getByRole("button", { name: "Confirm and save" })
    );

    expect(await screen.findByTestId("repo-take-error")).toHaveTextContent(
      /What is saved has changed/i
    );
    await user.click(
      screen.getByRole("button", { name: "Run analysis again" })
    );
    expect(analyseRepository).toHaveBeenCalledTimes(2);
  });
});
