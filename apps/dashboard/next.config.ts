import path from "node:path";
import type { NextConfig } from "next";

const root = path.resolve(process.cwd(), "../..");

const config: NextConfig = {
  // Image Docker autonome : server.js + dépendances tracées depuis la racine du monorepo.
  output: "standalone",
  outputFileTracingRoot: root,
  turbopack: { root },
  // The dataset action enforces 4 MiB per file. Allow room for the multipart envelope.
  experimental: { serverActions: { bodySizeLimit: "5mb" } },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
