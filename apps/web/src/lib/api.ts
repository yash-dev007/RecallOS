import { isSupportedLanguage } from "./format";

// Empty base = same-origin requests (the Next server can reach the API even
// when the browser is on a phone). On Vercel the root vercel.json rewrites
// /api/* to the `api` service (the web service also holds a binding to it via
// API_URL for server-side calls); locally next.config.ts proxies to the API.
// `??` alone is not enough: an empty-string env var on Vercel must also fall back.
function resolveApiBase(): string {
  const configured = (process.env.NEXT_PUBLIC_API_URL ?? "").trim().replace(/\/+$/, "");
  if (!configured) return "";
  const isLocal = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(configured);
  const onLocalHost =
    typeof window !== "undefined" && ["localhost", "127.0.0.1"].includes(window.location.hostname);
  // A localhost base baked into a production build (copied local .env) is
  // unreachable for real visitors; use the same-origin proxy instead.
  if (isLocal && typeof window !== "undefined" && !onLocalHost) return "";
  return configured;
}

const API_BASE = resolveApiBase();

const TOKEN_KEY = "recallos-token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function formatApiError(
  err: unknown,
  fallback = "We couldn’t complete that request. Please try again."
): string {
  if (err instanceof ApiError) {
    if (err.status >= 500) {
      return "The server encountered an error. Please try again in a moment.";
    }
    return err.message || fallback;
  }
  if (err instanceof DOMException && (err.name === "AbortError" || err.name === "TimeoutError")) {
    return "The request timed out. Please try again.";
  }
  if (err instanceof TypeError) {
    return "Unable to reach the server. Please check your connection or try again later.";
  }
  if (err instanceof Error) {
    const msg = err.message.trim();
    if (/failed to fetch|networkerror|load failed/i.test(msg)) {
      return "Unable to reach the server. Please check your connection or try again later.";
    }
    if (msg) return msg;
  }
  return fallback;
}

function responseDetail(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object" || !("detail" in data)) return fallback;
  const detail = data.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (!Array.isArray(detail)) return fallback;
  const messages = detail.flatMap((issue: unknown) => {
    if (!issue || typeof issue !== "object" || !("msg" in issue) || typeof issue.msg !== "string") return [];
    const location = "loc" in issue && Array.isArray(issue.loc)
      ? issue.loc.filter((part: unknown) => typeof part === "string" || typeof part === "number")
        .filter((part: string | number, index: number) => index !== 0 || !["body", "query", "path"].includes(String(part)))
        .join(".")
      : "";
    return [location ? `${location}: ${issue.msg}` : issue.msg];
  });
  return messages.join("; ") || fallback;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      detail = responseDetail(await res.json(), detail);
    } catch {
      /* non-JSON error body */
    }
    const error = new ApiError(res.status, detail);
    if (res.status >= 500) error.message = formatApiError(error);
    throw error;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => apiFetch<T>(path),
  post: <T>(path: string, body?: unknown) =>
    apiFetch<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    apiFetch<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: <T>(path: string) => apiFetch<T>(path, { method: "DELETE" }),
};

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  has_mock_history: boolean;
  preferences: {
    book_language: string;
    explanation_language: string;
    answer_language: string;
    tts_speaker: string;
    timezone: string;
    daily_goal_minutes: number;
    onboarded: boolean;
  };
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface Book {
  id: string;
  title: string;
  author: string;
  category: string;
  language: string;
  status: string;
  error_message: string;
  page_count: number;
  word_count: number;
  can_reindex?: boolean;
  created_at: string | null;
  progress?: { page: number; percent: number };
}

export interface Chapter {
  id: string;
  title: string;
  ordinal: number;
  start_page: number;
  end_page: number;
}

export function speakWithBrowser(text: string, language: string): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = isSupportedLanguage(language) ? language : "en-IN";
  const voice = window.speechSynthesis
    .getVoices()
    .find((v) => v.lang.toLowerCase().startsWith(utterance.lang.slice(0, 2)));
  if (voice) utterance.voice = voice;
  window.speechSynthesis.speak(utterance);
}

export async function speakText(text: string, language: string): Promise<string> {
  const token = getToken();
  const res = await fetch(`${API_BASE}/api/v1/voice/speak`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ text, language }),
  });
  if (!res.ok) throw new ApiError(res.status, "Speech generation failed");
  if ((res.headers.get("content-type") ?? "").includes("application/json")) {
    const data = (await res.json()) as { mode: string; text: string; language: string };
    speakWithBrowser(data.text, data.language);
    return data.mode;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  await audio.play();
  audio.onended = () => URL.revokeObjectURL(url);
  return "bulbul";
}
