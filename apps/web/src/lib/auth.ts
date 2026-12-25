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
    if (values.password.length < 8) {
      return { error: "Password must be at least 8 characters long." };
    }
    return {
      payload: {
        email,
        password: values.password,
        display_name: (values.name ?? "").trim(),
      },
    };
  }
  return { payload: { email, password: values.password } };
}
