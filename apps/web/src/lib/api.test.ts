import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch, ApiError, formatApiError } from "./api";

describe("apiFetch", () => {
  beforeEach(() => {
    vi.stubGlobal("window", { localStorage: { getItem: () => null } });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("posts registration JSON on the site origin by default", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 201 }));
    vi.stubGlobal("fetch", fetch);
    const body = JSON.stringify({ email: "student@example.org", password: "example-password" });
    await apiFetch("/api/v1/auth/register", { method: "POST", body });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/auth/register");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(body);
    expect(init.headers.get("Content-Type")).toBe("application/json");
  });

  it("formats FastAPI validation errors without echoing submitted input", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: [{ loc: ["body", "daily_goal_minutes"], msg: "Input should be greater than or equal to 5", input: -10 }],
    }), { status: 422 })));
    await expect(apiFetch("/api/v1/me/preferences")).rejects.toMatchObject({
      status: 422,
      message: "daily_goal_minutes: Input should be greater than or equal to 5",
    });
  });

  it.each([null, { detail: { private: "details" } }, { detail: [null, {}] }])(
    "uses a readable fallback for an unexpected error shape", async (body) => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 400 })));
      await expect(apiFetch("/test")).rejects.toMatchObject({ message: "Request failed (400)" });
    },
  );

  it("hides server details even when a caller displays the error message directly", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Database internals" }), { status: 500 })));
    await expect(apiFetch("/test")).rejects.toThrow("The server encountered an error. Please try again in a moment.");
  });

  it.each([new Headers({ "X-Request-ID": "request-1" }), [["X-Request-ID", "request-1"]] as [string, string][]])(
    "preserves all supported request header forms", async (headers) => {
      const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
      vi.stubGlobal("fetch", fetch);
      await expect(apiFetch("/test", { headers })).resolves.toBeUndefined();
      const sent = new Headers(fetch.mock.calls[0][1].headers);
      expect(sent.get("X-Request-ID")).toBe("request-1");
    },
  );

  it("preserves an explicit body content type", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch", fetch);
    await apiFetch("/test", { method: "POST", body: "hello", headers: { "Content-Type": "text/plain" } });
    expect(new Headers(fetch.mock.calls[0][1].headers).get("Content-Type")).toBe("text/plain");
  });
});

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
