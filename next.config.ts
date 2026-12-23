import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingExcludes: {
    "/*": ["./dist-engine/**/*", "./build-engine/**/*", "./release/**/*", "./desktop/**/*"],
    "next-server": ["./dist-engine/**/*", "./build-engine/**/*", "./release/**/*", "./desktop/**/*"],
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
