import type { NextConfig } from "next";

import path from "path";

const desktopExport = process.env.DESKTOP_EXPORT === "1";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  ...(desktopExport ? {
    output: "export" as const,
    trailingSlash: true,
    images: { unoptimized: true },
    env: {
      NEXT_PUBLIC_DESKTOP: "1",
      NEXT_PUBLIC_SERVER_ORIGIN: process.env.TRINETRA_SERVER_ORIGIN || "http://127.0.0.1:8000",
    },
  } : {}),
  outputFileTracingRoot: process.cwd(),
  webpack: (config) => {
    config.resolve.modules = [
      path.resolve(process.cwd(), "node_modules"),
    ];
    return config;
  },
};

export default nextConfig;
