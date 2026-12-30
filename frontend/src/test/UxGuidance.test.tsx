import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { GatePage } from "../components/GatePage";

describe("Job 3: clear next-step guidance on Gate results", () => {
  it("shows actionable next-step text on BLOCK and PASS verdicts", async () => {
    const user = userEvent.setup();
    const client = createMockApiClient();
    const gates = await client.listGates();
    const sampleGate = await client.getGate(gates[0].id);

    vi.spyOn(client, "listGates").mockResolvedValue([gates[0]]);
    vi.spyOn(client, "getGate")
      .mockResolvedValueOnce({ ...sampleGate, verdict: "block" })
      .mockResolvedValueOnce({ ...sampleGate, verdict: "pass" });

    render(<GatePage client={client} />);
    const row = await screen.findByTestId(`gate-row-${gates[0].id}`);

    await user.click(within(row).getByRole("button"));
    expect(await screen.findByTestId("gate-next-step")).toHaveTextContent(
      "do not release yet"
    );

    await user.click(within(row).getByRole("button"));
    expect(await screen.findByTestId("gate-next-step")).toHaveTextContent(
      "you can release this version"
    );
  });
});
