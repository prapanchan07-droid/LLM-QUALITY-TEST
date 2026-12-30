import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockApiClient } from "../api";
import { CasesPage } from "../components/CasesPage";
import { AppsPage } from "../components/AppsPage";
import css from "../index.css?raw";

/** The declarations of every rule whose selector list has exactly this selector. */
function declarations(selector: string): string {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[1].split(",").some((s) => s.trim() === selector))
    .map((m) => m[2])
    .join(";");
}

// jsdom lays nothing out: these check where the text is put and which rules
// apply there, not what it looks like.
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
    expect((await screen.findByText(longTamil)).closest(".table-wrap table")).not.toBeNull();
    expect(screen.getByText(longHindi).closest(".table-wrap table")).not.toBeNull();
    // A table wider than the screen scrolls in its box, and a long name wraps.
    // The last one wins: the stylesheet has this rule twice.
    const scroll = [...declarations(".table-wrap").matchAll(/overflow-x:\s*([a-z]+)/g)];
    expect(scroll.pop()?.[1]).toBe("auto");
    expect(declarations(".main table")).toContain("overflow-wrap: break-word");
    for (const cell of ["th", "td"]) expect(declarations(cell)).not.toContain("nowrap");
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
    const question = await screen.findByText(longQ);
    expect(question.closest(".table-wrap table")).not.toBeNull();
    // What is expected is written in words, not shown as the stored JSON.
    const row = screen.getByTestId("case-row-case-ml-1");
    expect(row).toHaveTextContent("₹299");
    expect(row).toHaveTextContent("28 நாட்கள்");
    expect(row).toHaveTextContent("Tamil");
    expect(row.textContent).not.toMatch(/[{}\[\]]|must_contain|"language"/);
    expect(screen.queryByRole("button", { name: "Previous" })).not.toBeInTheDocument();
  });
});
