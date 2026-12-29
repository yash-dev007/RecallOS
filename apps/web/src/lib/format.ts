// English plus the 10 Indic languages Sarvam serves (Bulbul / Mayura /
// Sarvam-105B). Keep in sync with apps/api/app/languages.py.
export const LANGUAGES = [
  { code: "en-IN", label: "English" },
  { code: "bn-IN", label: "Bengali (বাংলা)" },
  { code: "gu-IN", label: "Gujarati (ગુજરાતી)" },
  { code: "hi-IN", label: "Hindi (हिन्दी)" },
  { code: "kn-IN", label: "Kannada (ಕನ್ನಡ)" },
  { code: "ml-IN", label: "Malayalam (മലയാളം)" },
  { code: "mr-IN", label: "Marathi (मराठी)" },
  { code: "od-IN", label: "Odia (ଓଡ଼ିଆ)" },
  { code: "pa-IN", label: "Punjabi (ਪੰਜਾਬੀ)" },
  { code: "ta-IN", label: "Tamil (தமிழ்)" },
  { code: "te-IN", label: "Telugu (తెలుగు)" },
] as const;

export type LanguageCode = (typeof LANGUAGES)[number]["code"];

// Bulbul v4 personas offered in onboarding and settings. Empty means the
// server default (SARVAM_TTS_DEFAULT_SPEAKER, currently aparna_en_edtech).
export const TTS_VOICES = [
  { value: "", label: "Aparna — default" },
  { value: "aparna_en_edtech", label: "Aparna — teaching" },
  { value: "aparna_en_companion", label: "Aparna — companion" },
  { value: "aparna_hi_customer", label: "Aparna — Hindi customer" },
  { value: "aparna_hi_kyc", label: "Aparna — Hindi KYC" },
] as const;

export function isSupportedLanguage(code: string): code is LanguageCode {
  return LANGUAGES.some((l) => l.code === code);
}

export function languageLabel(code: string): string {
  return LANGUAGES.find((l) => l.code === code)?.label ?? code;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function relativeDue(iso: string | null | undefined): string {
  if (!iso) return "not scheduled";
  const ms = new Date(iso).getTime() - Date.now();
  const days = Math.round(ms / 86_400_000);
  if (days < 0) return `overdue by ${Math.abs(days)}d`;
  if (days === 0) return "due today";
  if (days === 1) return "tomorrow";
  return `in ${days} days`;
}
