import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, createMockApiClient, formatApiError } from "../api";
import { RunsPage } from "../components/RunsPage";

describe("PART 6: robustness", () => {
  it("turns stopped-API network errors into a clear plain-English message", () => {
    expect(formatApiError(new TypeError("Failed to fetch"), "fallback")).toContain(
      "Could not reach the API server"
    );
    expect(formatApiError(new Error("NetworkError when attempting to fetch resource."), "fallback")).toContain(
      "Could not reach the API server"
    );
  });

  it("shows stopped-API message with working Retry button on RunsPage", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const spy = vi
      .spyOn(client, "listRuns")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce([]);

    render(<RunsPage client={client} onSelectRun={() => {}} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not reach the API server"
    );
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/No runs yet/i)).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("shows 'Enter the admin key' on 401 expired auth", async () => {
    const client = createMockApiClient();
    vi.spyOn(client, "listRuns").mockRejectedValueOnce(new ApiError("Unauthorized", 401));
    render(<RunsPage client={client} onSelectRun={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter the admin key");
  });

  it("prevents duplicate Start run calls on rapid double-click", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    let resolveRun!: (v: { id: string; status: "pending" }) => void;
    const createRunSpy = vi.spyOn(client, "createRun").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRun = resolve;
        })
    );

    render(<RunsPage client={client} onSelectRun={() => {}} />);
    const startBtn = await screen.findByRole("button", { name: "Start run" });
    await waitFor(() => expect(startBtn).toBeEnabled());

    await user.click(startBtn);
    await user.click(startBtn);
    expect(createRunSpy).toHaveBeenCalledTimes(1);

    resolveRun({ id: "run-new-1", status: "pending" });
  });
});
