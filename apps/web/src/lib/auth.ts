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

export const PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_LENGTH = 128;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export function isValidEmail(value: string): boolean {
  const email = value.trim();
  return Array.from(email).length <= 320 && EMAIL_PATTERN.test(email);
}

export function prepareAuthPayload(
  mode: AuthMode,
  values: AuthFormValues
): { payload: AuthPayload; error?: never } | { payload?: never; error: string } {
  const email = values.email.trim();
  if (!email) {
    return { error: "Please enter your email address." };
  }
  if (!isValidEmail(email)) {
    return { error: "Please enter a valid email address." };
  }
  if (!values.password) {
    return { error: "Please enter your password." };
  }
  if (Array.from(values.password).length > PASSWORD_MAX_LENGTH) {
    return { error: `Password must be ${PASSWORD_MAX_LENGTH} characters or fewer.` };
  }
  if (mode === "register") {
    if (Array.from(values.password).length < PASSWORD_MIN_LENGTH) {
      return { error: `Password must be at least ${PASSWORD_MIN_LENGTH} characters long.` };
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

export interface PasswordStrength {
  score: 0 | 1 | 2 | 3;
  label: "Too short" | "Weak" | "Good" | "Strong";
  checks: {
    length: boolean;
    variety: boolean;
    long: boolean;
  };
}

export function passwordStrength(password: string): PasswordStrength {
  const length = Array.from(password).length >= PASSWORD_MIN_LENGTH;
  const hasLetter = /[a-zA-Z]/.test(password);
  const hasNumberOrSymbol = /[^a-zA-Z]/.test(password);
  const variety = hasLetter && hasNumberOrSymbol;
  const long = Array.from(password).length >= 12 && variety;
  const checks = { length, variety, long };
  if (!password || !length) {
    return { score: 0, label: "Too short", checks };
  }
  const passed = Number(length) + Number(variety) + Number(long);
  if (passed >= 3) return { score: 3, label: "Strong", checks };
  if (passed === 2) return { score: 2, label: "Good", checks };
  return { score: 1, label: "Weak", checks };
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
