/** Six commercial entry points. Historical modules retain their existing routes. */
export const PRODUCTS = [
  { id: "verify", name: "Agent Verify", verb: "Verify delivered work", route: "/v1/verify/prepare",
    description: "Commit the criteria, collect independent evidence and verify a signed decision.",
    limit: "The decision covers the declared criteria and the quality of the observer." },
  { id: "audit", name: "Agent Audit", verb: "Choose your assurance",
    route: "/v1/audit/prepare", description: "Inspect critical items and a committed sample with an explicit risk limit.",
    limit: "Statistical assurance requires consent, a complete population and valid sampling." },
  { id: "transfer", name: "Agent Transfer", verb: "Resume authorized work",
    route: "/v1/transfers/export", description: "Carry a manifest of artifacts and dependencies to the next agent.",
    limit: "Revalidate permissions and artifacts at consumption. Hidden dependencies can prevent safe reuse." },
  { id: "independence", name: "Agent Independence", verb: "Check shared origins",
    route: "/v1/independence/analyze", description: "Find disjoint declared evidence and return verifiable bounds.",
    limit: "Disjoint declared provenance does not establish statistical independence." },
  { id: "topology", name: "Agent Topology", verb: "Plan under constraints",
    route: "/v1/topology/solve", description: "Assign tasks within declared capacities, dependencies, cost and deadlines.",
    limit: "Costs and durations are inputs. Feasible, optimal and unknown results have different meanings." },
  { id: "sync", name: "Agent Sync", verb: "Coordinate safely",
    route: "/v1/sync", description: "Coordinate tasks, durable messages and reservations with fencing epochs.",
    limit: "Workers must enforce the current epoch before changing shared resources." },
] as const;

