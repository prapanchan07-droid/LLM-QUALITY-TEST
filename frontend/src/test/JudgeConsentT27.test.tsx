import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApiError, createHttpApiClient, createMockApiClient } from "../api";
import { RunDetailPage } from "../components/RunDetailPage";

const CONSENT_LABEL =
  "My replies are synthetic or public and may be sent to Gemini";

describe("T27: LLM judge consent checkbox", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("handles all four checkbox combinations and disables Evaluate when judge lacks consent", async () => {
    const user = userEvent.setup();
    const base = createMockApiClient();
    const spy = vi.spyOn(base, "evaluateRun");

    render(<App client={base} mockMode />);
    await user.click(await screen.findByRole("button", { name: "run-001" }));
    await screen.findByRole("heading", { name: "Run run-001" });

    const judgeBox = screen.getByLabelText(/Use LLM judge/);
    const consentBox = screen.getByLabelText(CONSENT_LABEL);
    const evalBtn = screen.getByRole("button", { name: "Evaluate" });

    // 1. Both unticked -> enabled, sends { judge: false }
    expect(judgeBox).not.toBeChecked();
    expect(consentBox).not.toBeChecked();
    expect(evalBtn).toBeEnabled();
    await user.click(evalBtn);
    expect(spy).toHaveBeenLastCalledWith("run-001", { judge: false });

    // 2. Judge ticked, consent unticked -> disabled
    await user.click(judgeBox);
    expect(judgeBox).toBeChecked();
    expect(consentBox).not.toBeChecked();
    expect(evalBtn).toBeDisabled();

    // 3. Both ticked -> enabled, sends { judge: true, allowExternalLlm: true }
    await user.click(consentBox);
    expect(evalBtn).toBeEnabled();
    await user.click(evalBtn);
    expect(spy).toHaveBeenLastCalledWith("run-001", {
      judge: true,
      allowExternalLlm: true,
    });

    // 4. Judge unticked, consent ticked -> enabled, sends { judge: false }
    await user.click(judgeBox);
    expect(judgeBox).not.toBeChecked();
    expect(consentBox).toBeChecked();
    expect(evalBtn).toBeEnabled();
    await user.click(evalBtn);
    expect(spy).toHaveBeenLastCalledWith("run-001", { judge: false });
  });

  it("resets both checkboxes when switching to another run", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();

    const { rerender } = render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );
    await screen.findByRole("heading", { name: "Run run-001" });

    const judgeBox = screen.getByLabelText(/Use LLM judge/);
    const consentBox = screen.getByLabelText(CONSENT_LABEL);
    await user.click(judgeBox);
    await user.click(consentBox);
    expect(judgeBox).toBeChecked();
    expect(consentBox).toBeChecked();

    rerender(
      <RunDetailPage client={client} runId="run-002" onBack={() => {}} />
    );
    await screen.findByRole("heading", { name: "Run run-002" });
    expect(screen.getByLabelText(/Use LLM judge/)).not.toBeChecked();
    expect(screen.getByLabelText(CONSENT_LABEL)).not.toBeChecked();
  });

  it("displays a 422 error message verbatim", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const msg =
      "allow_external_llm=true is required before sending replies to Gemini";
    vi.spyOn(client, "evaluateRun").mockRejectedValue(new ApiError(msg, 422));

    render(
      <RunDetailPage client={client} runId="run-001" onBack={() => {}} />
    );
    await screen.findByRole("heading", { name: "Run run-001" });

    await user.click(screen.getByLabelText(/Use LLM judge/));
    await user.click(screen.getByLabelText(CONSENT_LABEL));
    await user.click(screen.getByRole("button", { name: "Evaluate" }));

    expect(await screen.findByText(msg)).toBeInTheDocument();
  });

  it("HTTP client sends allow_external_llm=true only when both judge and allowExternalLlm are true", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "run-001", judge: false }), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const http = createHttpApiClient("http://127.0.0.1:8010", () => "k");

    await http.evaluateRun("run-001");
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8010/runs/run-001/evaluate?judge=false"
    );

    await http.evaluateRun("run-001", { judge: false, allowExternalLlm: true });
    expect(fetchMock.mock.calls[1][0]).toBe(
      "http://127.0.0.1:8010/runs/run-001/evaluate?judge=false"
    );

    await http.evaluateRun("run-001", { judge: true, allowExternalLlm: false });
    expect(fetchMock.mock.calls[2][0]).toBe(
      "http://127.0.0.1:8010/runs/run-001/evaluate?judge=true"
    );

    await http.evaluateRun("run-001", { judge: true, allowExternalLlm: true });
    expect(fetchMock.mock.calls[3][0]).toBe(
      "http://127.0.0.1:8010/runs/run-001/evaluate?judge=true&allow_external_llm=true"
    );
  });
});
