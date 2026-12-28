import { describe, expect, it } from "vitest";
import { getActiveSectionIndex } from "./scroll";

describe("getActiveSectionIndex", () => {
  it("returns 0 when all sections are below threshold", () => {
    expect(getActiveSectionIndex([400, 900, 1400], 300)).toBe(0);
  });

  it("returns the last section whose top is at or above threshold", () => {
    expect(getActiveSectionIndex([-200, 250, 300, 800], 300)).toBe(2);
  });

  it("handles empty input", () => {
    expect(getActiveSectionIndex([], 300)).toBe(0);
  });
});
