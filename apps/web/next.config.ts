import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

export default function nextConfig(phase: string): NextConfig {
  const upstream = (process.env.API_URL?.trim() || "http://127.0.0.1:8000").replace(/\/+$/, "");
  return {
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
