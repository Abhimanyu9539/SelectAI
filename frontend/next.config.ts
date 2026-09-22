import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Off, so the event stream from the API isn't buffered.
  compress: false,
  // The browser calls /api/... on this app; Next.js passes it to FastAPI.
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.API_ORIGIN ?? "http://localhost:8000"}/:path*`,
      },
    ];
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
