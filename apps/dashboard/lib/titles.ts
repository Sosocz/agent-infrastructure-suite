import type { Product } from "./api.ts";

export const TITLES: Record<Product, [string, string]> = {
  failures: ["FailureBank", "Failures recorded by your agents, and resolutions attested by observers."],
  datasets: ["Dataset Passport", "Registered datasets with server-computed fingerprints and lineage."],
  transfers: ["Agent Transfer", "Portable mission manifests, with the plan recomputed by the server."],
  experiments: ["Experiment Vault", "Experiment manifests, artifacts and paired metric comparisons."],
  knowledge: ["Knowledge Expiration", "Knowledge sources, their time to live, revalidation and invalidation."],
};
