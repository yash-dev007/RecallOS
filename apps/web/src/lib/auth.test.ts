import { describe, expect, it } from "vitest";
import { passwordStrength, prepareAuthPayload, readSession } from "./auth";

describe("prepareAuthPayload", () => {
  it.each([
    { email: "bad@@example.org" }, { email: "bad email@example.org" },
    { email: "no-tld@example" }, { name: "a".repeat(121) },
    { password: "p".repeat(129) },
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

  it("rejects oversized passwords on login too", () => {
    const res = prepareAuthPayload("login", {
      email: "ada@example.com",
      password: "p".repeat(129),
    });
    expect(res.error).toContain("128 characters");
  });

  it("validates email shape on login and register", () => {
    for (const mode of ["login", "register"] as const) {
      const res = prepareAuthPayload(mode, { email: "not-an-email", password: "secret-password" });
      expect(res.error).toContain("valid email");
    }
  });

  it("requires non-empty email", () => {
    const res = prepareAuthPayload("login", {
      email: "   ",
      password: "secret",
    });
    expect(res.error).toContain("email");
  });
});

describe("passwordStrength", () => {
  it("rates length, variety and long passphrases", () => {
    expect(passwordStrength("")).toMatchObject({ score: 0, label: "Too short" });
    expect(passwordStrength("short")).toMatchObject({ score: 0, label: "Too short" });
    expect(passwordStrength("onlyletters")).toMatchObject({ score: 1, label: "Weak" });
    expect(passwordStrength("letters123")).toMatchObject({ score: 2, label: "Good" });
    expect(passwordStrength("longer-passphrase-42")).toMatchObject({ score: 3, label: "Strong" });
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
