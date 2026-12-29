import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

// Browser calls are same-origin (/api/v1/...) unless NEXT_PUBLIC_API_URL points
// straight at the API, so the Next server can reach the API even when the
// browser is on a phone. On Vercel the top-level rewrites in the root
// vercel.json route /api/* to the `api` service directly; this rewrite is the
// fallback for local dev and for requests that reach the web service. API_URL
// is injected at runtime by the Vercel service binding (web -> api); locally
// it falls back to BACKEND_URL / NEXT_PUBLIC_API_URL / 127.0.0.1:8000.
const upstream = (
  process.env.API_URL?.trim() ||
  process.env.BACKEND_URL?.trim() ||
  process.env.NEXT_PUBLIC_API_URL?.trim() ||
  "http://127.0.0.1:8000"
)
  .replace(/\/+$/, "")
  .replace(/\/api\/v1$/, "");

export default function nextConfig(phase: string): NextConfig {
  return {
    poweredByHeader: false,
    async headers() {
      return [
        {
          source: "/:path*",
          headers: [
            { key: "X-Content-Type-Options", value: "nosniff" },
            { key: "X-Frame-Options", value: "DENY" },
            { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
            { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self)" },
            { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
          ],
        },
      ];
    },
    async rewrites() {
      return [{ source: "/api/v1/:path*", destination: `${upstream}/api/v1/:path*` }];
    },
    // Live transcription and PDF indexing can outlast a short proxy timeout.
    experimental: { proxyTimeout: 180_000 },
    // A production build must not replace chunks served by a running dev server.
    distDir: phase === PHASE_DEVELOPMENT_SERVER ? ".next-dev" : ".next",
    reactStrictMode: true,
    devIndicators: false,
  };
}
