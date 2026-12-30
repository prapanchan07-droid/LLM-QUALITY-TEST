import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { GatePage } from "../components/GatePage";

describe("PR #137 gate wording and settings", () => {
  it("shows plain-English labels for lost_question and unanswered_check and sends new policy overrides only when changed", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const gates = await client.listGates();
    const sampleGate = await client.getGate(gates[0].id);

    vi.spyOn(client, "listGates").mockResolvedValue([gates[0]]);
    vi.spyOn(client, "getGate").mockResolvedValue({
      ...sampleGate,
      verdict: "block",
      policy: {
        on_lost_question: "warn",
        min_lost_repeats: 4,
        max_small_fall: 0.25,
      },
      reasons: [
        {
          code: "lost_question",
          metric: "contains",
          severity: "high",
          message: "Always right before, always wrong now.",
        },
        {
          code: "unanswered_check",
          metric: "right_tool",
          severity: "high",
          message: "No reply for right_tool in candidate.",
        },
      ],
    });
    const createGateSpy = vi.spyOn(client, "createGate").mockResolvedValue({
      ...sampleGate,
      verdict: "pass",
    });

    render(<GatePage client={client} />);
    const row = await screen.findByTestId(`gate-row-${gates[0].id}`);
    await user.click(within(row).getByRole("button"));

    expect(
      await screen.findByText("A question went from always right to always wrong")
    ).toBeInTheDocument();
    expect(
      screen.getByText("The new version got no reply for a check")
    ).toBeInTheDocument();

    const policyDetails = screen.getByTestId("gate-policy-used");
    expect(policyDetails).toHaveTextContent("On lost question: warn");
    expect(policyDetails).toHaveTextContent(
      "Minimum repeats to block a lost question: 4"
    );
    expect(policyDetails).toHaveTextContent(
      "Largest allowed fall in a small check: 0.25"
    );

    // Defaults are not sent; changing sends only the changed keys.
    await user.click(screen.getByText(/Gate settings \(optional/i));
    const minRepeats = screen.getByLabelText(
      "Minimum repeats to block a lost question"
    );
    const maxSmallFall = screen.getByLabelText(
      "Largest allowed fall in a small check"
    );
    expect(minRepeats).toHaveValue(5);
    expect(maxSmallFall).toHaveValue(0.5);

    await user.selectOptions(screen.getByLabelText("Baseline run"), "run-001");
    await user.selectOptions(
      screen.getByLabelText("Candidate run"),
      "run-errors-only"
    );
    await user.clear(minRepeats);
    await user.type(minRepeats, "6");
    await user.selectOptions(screen.getByLabelText("On lost question"), "warn");

    await user.click(screen.getByRole("button", { name: "Run gate" }));
    await waitFor(() => expect(createGateSpy).toHaveBeenCalledTimes(1));
    expect(createGateSpy.mock.calls[0][0].policy).toEqual({
      min_lost_repeats: 6,
      on_lost_question: "warn",
    });
  });
});
