import type { NextConfig } from "next";

// The Python backend (reelgen/studio/server.py), started by `reelgen studio`.
const API = process.env.REELGEN_API ?? "http://127.0.0.1:4101";

const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  reactStrictMode: true,
  // /api is proxied to the Python backend; the default 10 MB cap failed New look uploads with a 500 (the dialog also
  // shrinks screenshots now, this is headroom)
  experimental: { proxyClientMaxBodySize: "40mb" },
  // the dev badge sits on top of the sidebar footer
  devIndicators: false,
  async redirects() {
    return [{ source: "/", destination: "/library/cast", permanent: false }];
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API}/api/:path*` },
      { source: "/files/:path*", destination: `${API}/files/:path*` },
    ];
  },
};

export default nextConfig;
