import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Produces a minimal self-contained server in .next/standalone → small Docker image.
  output: "standalone",
  // Deployed, "/api/..." is forwarded to the backend by app/api/[...path]/route.ts (BACKEND_URL at runtime).
  // Standard browser protections for every page (not for /api: the PDF must be shown in an <iframe>)
  async headers() {
    return [
      {
        source: "/((?!api/).*)",
        headers: [
          { key: "X-Frame-Options", value: "DENY" }, // nobody may embed DocFlow (clickjacking)
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
