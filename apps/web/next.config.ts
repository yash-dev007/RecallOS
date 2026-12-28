import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

// Browser calls are same-origin (/api/v1/...) unless NEXT_PUBLIC_API_URL points
// straight at the API. On Vercel the top-level rewrites in the root vercel.json
// route /api/* to the `api` service directly; this rewrite is the fallback for
// local dev and for requests that reach the web service. API_URL is injected
// at runtime by the Vercel service binding (web -> api); locally it falls back
// to BACKEND_URL / NEXT_PUBLIC_API_URL / localhost:8000.
const backend = (
  process.env.API_URL ??
  process.env.BACKEND_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000"
)
  .trim()
  .replace(/\/+$/, "")
  .replace(/\/api\/v1$/, "") || "http://localhost:8000";

export default function nextConfig(phase: string): NextConfig {
  return {
    // A production build must not replace chunks served by a running dev server.
    distDir: phase === PHASE_DEVELOPMENT_SERVER ? ".next-dev" : ".next",
    reactStrictMode: true,
    devIndicators: false,
    async rewrites() {
      return [{ source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` }];
    },
  };
}
