import { describe, expect, it } from "vitest";
import { prepareAuthPayload } from "./auth";

describe("prepareAuthPayload", () => {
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
