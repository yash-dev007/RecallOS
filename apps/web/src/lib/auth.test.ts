import { describe, expect, it } from "vitest";
import { prepareAuthPayload, readSession } from "./auth";

describe("prepareAuthPayload", () => {
  it.each([
    { email: "bad@@example.org" }, { email: "bad email@example.org" },
    { name: "a".repeat(121) }, { password: "📚".repeat(4) },
  ])("rejects invalid registration fields", (invalid) => {
    expect(prepareAuthPayload("register", {
      email: "reader@example.org", password: "example-only", ...invalid,
    }).error).toBeTruthy();
  });
  it("trims email and display_name on register", () => {
    const res = prepareAuthPayload("register", {
      email: "  ada@example.com  ",
      password: "secret-password",
      name: "  Ada Lovelace  ",
    });
    expect(res).toEqual({
      payload: {
        email: "ada@example.com",
        password: "secret-password",
        display_name: "Ada Lovelace",
      },
    });
  });

  it("rejects short passwords on register", () => {
    const res = prepareAuthPayload("register", {
      email: "ada@example.com",
      password: "short",
      name: "Ada",
    });
    expect(res.error).toContain("8 characters");
  });

  it("requires non-empty email", () => {
    const res = prepareAuthPayload("login", {
      email: "   ",
      password: "secret",
    });
    expect(res.error).toContain("email");
  });
});

it("rejects incomplete success responses before storing a token", () => {
  const user = { id: "reader", preferences: { onboarded: false } };
  for (const value of [null, {}, { user }, { access_token: "example", token_type: "bearer" },
    { user, access_token: " ", token_type: "bearer" }]) {
    expect(() => readSession(value)).toThrow("confirm");
  }
  expect(readSession({ user, access_token: "example", token_type: "bearer" })).toEqual({
    token: "example", onboarded: false,
  });
});
