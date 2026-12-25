import { describe, expect, it } from "vitest";
import { languageLabel, relativeDue } from "./format";

describe("format helpers", () => {
  it("labels supported languages", () => {
    expect(languageLabel("mr-IN")).toContain("Marathi");
    expect(languageLabel("xx-YY")).toBe("xx-YY");
  });

  it("describes due dates", () => {
    expect(relativeDue(new Date(Date.now() - 86_400_000).toISOString())).toContain("overdue");
    expect(relativeDue(new Date(Date.now() + 86_400_000).toISOString())).toBe("tomorrow");
    expect(relativeDue(null)).toBe("not scheduled");
  });
});
