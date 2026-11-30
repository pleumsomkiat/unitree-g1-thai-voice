import type { NextConfig } from "next";

const backendUrl = (process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const lanOrigins = (process.env.DEV_ALLOWED_ORIGINS ?? "").split(",").map(value => value.trim()).filter(Boolean);

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1", ...lanOrigins],
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backendUrl}/api/:path*` },
      { source: "/audio/:path*", destination: `${backendUrl}/audio/:path*` },
    ];
  },
};

export default nextConfig;
