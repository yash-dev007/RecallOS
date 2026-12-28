import type { AuthResponse } from "./api";

export type AuthMode = "login" | "register";

export interface AuthFormValues {
  email: string;
  password: string;
  name?: string;
}

export type AuthPayload =
  | { email: string; password: string }
  | { email: string; password: string; display_name: string };

export function prepareAuthPayload(
  mode: AuthMode,
  values: AuthFormValues
): { payload: AuthPayload; error?: never } | { payload?: never; error: string } {
  const email = values.email.trim();
  if (!email) {
    return { error: "Please enter your email address." };
  }
  if (!values.password) {
    return { error: "Please enter your password." };
  }
  if (mode === "register") {
    if (Array.from(email).length > 320 || !/^[^\s@]+@[^\s@]+$/.test(email)) {
      return { error: "Please enter a valid email address." };
    }
    if (Array.from(values.password).length < 8) {
      return { error: "Password must be at least 8 characters long." };
    }
    const name = (values.name ?? "").trim();
    if (Array.from(name).length > 120) {
      return { error: "Name must be 120 characters or fewer." };
    }
    return {
      payload: {
        email,
        password: values.password,
        display_name: name,
      },
    };
  }
  return { payload: { email, password: values.password } };
}

export function readSession(value: unknown) {
  const response = value as AuthResponse | null;
  const token = response?.access_token;
  const onboarded = response?.user?.preferences?.onboarded;
  if (typeof token !== "string" || !token.trim() || response?.token_type !== "bearer"
    || !response.user?.id || typeof onboarded !== "boolean") {
    throw new Error("We couldn’t confirm your session. Please try logging in.");
  }
  return { token, onboarded };
}
