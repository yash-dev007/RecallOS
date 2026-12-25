import { describe, expect, it } from "vitest";
import { ApiError, formatApiError } from "./api";

describe("formatApiError", () => {
  it("hides 5xx details behind a friendly message", () => {
    const err = new ApiError(503, "Internal PostgreSQL traceback");
    expect(formatApiError(err)).toContain("server encountered an error");
  });

  it("preserves safe 4xx API messages", () => {
    const err = new ApiError(401, "Invalid email or password.");
    expect(formatApiError(err)).toBe("Invalid email or password.");
  });

  it("maps network TypeError to a friendly connection message", () => {
    const err = new TypeError("Failed to fetch");
    expect(formatApiError(err)).toContain("Unable to reach the server");
  });

  it("maps AbortError to a timeout message", () => {
    const err = new DOMException("The operation was aborted.", "AbortError");
    expect(formatApiError(err)).toContain("timed out");
  });
});
