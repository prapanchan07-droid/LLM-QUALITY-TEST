import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { CasesPage } from "../components/CasesPage";
import { AppsPage } from "../components/AppsPage";

describe("PART 4: layout safety for long names and Tamil/Hindi text", () => {
  it("renders long Tamil and Hindi app names inside a scrollable table wrapper", async () => {
    const client = createMockApiClient();
    const longTamil = "வைகை மொபைல் வாடிக்கையாளர் உதவி மையம் மிக நீண்ட பெயர் ".repeat(3).trim();
    const longHindi = "आदित्य कॉलेज सहायता केंद्र बहुत लंबा नाम ".repeat(3).trim();
    vi.spyOn(client, "listApps").mockResolvedValue([
      { id: "ta-1", name: longTamil, created_at: "2026-12-01T00:00:00Z" },
      { id: "hi-1", name: longHindi, created_at: "2026-12-02T00:00:00Z" },
    ]);

    render(<AppsPage client={client} operator />);
    expect(await screen.findByText(longTamil)).toBeInTheDocument();
    expect(screen.getByText(longHindi)).toBeInTheDocument();
    expect(document.querySelector(".table-wrap")).toBeInTheDocument();
  });

  it("renders long multilingual cases without raw JSON overflow", async () => {
    const client = createMockApiClient();
    const longQ = "எனது ரீசார்ஜ் திட்டத்தின் விலை மற்றும் காலாவதி தேதி என்ன? ".repeat(4).trim();
    vi.spyOn(client, "listSuiteCases").mockResolvedValue({
      total: 1,
      limit: 20,
      offset: 0,
      cases: [
        {
          id: "case-ml-1",
          category: "multilingual",
          group: "g1",
          input: { message: longQ },
          expected: { language: "ta", must_contain: ["₹299", "28 நாட்கள்"] },
          excluded: false,
          suspect_reason: null,
        },
      ],
    });

    render(<CasesPage client={client} />);
    expect(await screen.findByText(longQ)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Previous" })).not.toBeInTheDocument();
  });
});
