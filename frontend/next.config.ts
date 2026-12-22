import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Hide the floating "N" button in dev; compile and runtime errors still show up.
  devIndicators: false,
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
