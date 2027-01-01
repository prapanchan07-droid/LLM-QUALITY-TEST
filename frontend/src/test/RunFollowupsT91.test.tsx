import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { RunDetailPage } from "../components/RunDetailPage";

async function open(overrides: Record<string, unknown>, sends = 3) {
  const base = createMockApiClient();
  const run = await base.getRun("run-001");
  const client = {
    ...base,
    getRun: vi.fn().mockResolvedValue({
      ...run,
      status: "completed",
      incomplete: false,
      ...overrides,
    }),
    continueRun: vi.fn().mockResolvedValue({
      id: "run-001",
      status: sends ? "pending" : "completed",
      missing: sends,
    }),
  };
  render(<RunDetailPage client={client} runId="run-001" onBack={() => {}} />);
  return client;
}

describe("run follow-ups (T91)", () => {
  it("asks to check the chatbot before retrying when every question timed out", async () => {
    const client = await open({ to_ask: 3, to_retry: 3, all_timed_out: true });

    fireEvent.click(
      await screen.findByRole("button", { name: "Retry failed replies (3)" })
    );

    const warning = screen.getByTestId("check-chatbot-first");
    expect(warning).toHaveTextContent("Check the chatbot first");
    expect(warning).toHaveTextContent("Save and test");
    expect(client.continueRun).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByTestId("check-chatbot-first")).not.toBeInTheDocument();
    expect(client.continueRun).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: "Retry failed replies (3)" })
    );
    fireEvent.click(
      screen.getByRole("button", { name: "I checked it: send 3 messages" })
    );
    await waitFor(() => expect(client.continueRun).toHaveBeenCalledWith("run-001"));
  });

  it("asks the same before Continue", async () => {
    const client = await open({
      status: "failed",
      incomplete: true,
      to_ask: 5,
      to_retry: 2,
      all_timed_out: true,
    });

    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    expect(client.continueRun).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "I checked it: send 5 messages" })
    ).toBeInTheDocument();
  });

  it("marks a fully saved run as finished and says that nothing was sent", async () => {
    const client = await open(
      { status: "failed", to_ask: 0, to_retry: 0, can_finish: true },
      0
    );

    fireEvent.click(await screen.findByRole("button", { name: "Mark as finished" }));

    await waitFor(() => expect(client.continueRun).toHaveBeenCalledWith("run-001"));
    expect(await screen.findByTestId("continue-message")).toHaveTextContent(
      "The run is marked as finished. Nothing was sent."
    );
  });
});
