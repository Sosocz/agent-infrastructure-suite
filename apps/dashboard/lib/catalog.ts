/**
 * Public catalog: the six products and the eight historical modules, with the OpenAPI tags that hold
 * their routes. Wording follows docs/products.md; limits follow each product's documented scope.
 */
export type Category = "Products" | "Missions" | "Records";

export type Entry = {
  id: string; name: string; short: string; question: string; description: string;
  category: Category; tags: string[]; routes: string[]; limit: string;
  playground?: boolean; mcp?: string; docs?: string;
};

export const CATALOG: Entry[] = [
  { id: "verify", name: "Agent Verify", short: "VE", category: "Products", tags: ["Verify"],
    question: "Did the agent deliver what was committed?",
    description: "Commit the criteria before the work, collect evidence from an observer the producer does not control, and get a signed, replayable decision.",
    routes: ["POST /v1/verify/prepare", "POST /v1/verify/observe", "POST /v1/verify/{id}/finalize"],
    limit: "The decision covers the declared criteria and is only as strong as the observer and its separation from the producer.",
    mcp: "ais_verify_observe", docs: "/docs/quickstart" },
  { id: "audit", name: "Agent Audit", short: "AU", category: "Products", tags: ["Audit", "Certification"],
    question: "How much assurance do you need, and at what cost?",
    description: "Check every critical item and a committed random sample of the rest, with an explicit risk limit and a certificate that states which mode was used.",
    routes: ["POST /v1/audit/prepare", "POST /v1/audit/observe", "POST /v1/audit/recheck"],
    limit: "Statistical assurance requires explicit consent, a complete precommitted population and valid sampling. Critical items stay exhaustive.",
    docs: "/docs/certification" },
  { id: "transfer", name: "Agent Transfer", short: "TR", category: "Products", tags: ["Agent Transfer"],
    question: "Can another agent safely resume this mission?",
    description: "A portable manifest of the goal, task dependencies, completed tasks and artifact digests. The server recomputes what is ready instead of trusting the sender.",
    routes: ["POST /v1/transfers/export", "POST /v1/transfers/import", "POST /v1/transfers/{id}/revalidate"],
    limit: "Permissions and artifacts are revalidated at consumption. Hidden dependencies can still prevent safe reuse." },
  { id: "sync", name: "Agent Sync", short: "SY", category: "Products", tags: ["Sync"],
    question: "How do several agents share work without stepping on each other?",
    description: "Durable messages, task claims and path reservations with fencing epochs, presence and handoff when an agent becomes unavailable.",
    routes: ["POST /v1/sync", "GET /v1/sync/{workspace}/inbox", "GET /v1/sync/{workspace}/reservations"],
    limit: "Workers must check the current epoch before changing a shared resource. Sync does not lock files on disk." },
  { id: "independence", name: "Agent Independence", short: "IN", category: "Products", tags: ["Independence"],
    question: "Do your reviewers really rely on different evidence?",
    description: "Find the largest set of reviews with disjoint declared origins and return verifiable lower and upper bounds.",
    routes: ["POST /v1/independence/analyze"],
    limit: "Disjoint declared provenance does not establish statistical independence. Undeclared shared origins stay invisible.",
    playground: true },
  { id: "topology", name: "Agent Topology", short: "TO", category: "Products", tags: ["Topology"],
    question: "Which agent should do which task, within budget and deadline?",
    description: "Assign tasks to agents under dependencies, capacities, cost and deadline with a constraint solver, and say whether the answer is optimal, feasible or unknown.",
    routes: ["POST /v1/topology/solve"],
    limit: "Durations and costs are your estimates. An optimal schedule is optimal for the declared model only.",
    playground: true },
  { id: "coverage", name: "Agent Coverage", short: "CO", category: "Missions", tags: ["Agent Coverage", "Missions"],
    question: "Did the agent really do every item?",
    description: "Compare the mission's item list with observer proofs: exact coverage fractions, missing items, items claimed without proof and conflicting proofs.",
    routes: ["POST /v1/jobs", "POST /v1/events", "GET /v1/coverage/jobs/{id}"],
    limit: "Coverage counts proofs from the observer key. A proof is only as good as the check the observer ran.",
    mcp: "ais_missing_items", docs: "/docs/quickstart" },
  { id: "contract", name: "Agent Contract", short: "CT", category: "Missions", tags: ["Agent Contract"],
    question: "Does the result meet what was agreed before the work started?",
    description: "A contract fixed before execution (coverage, cost, deadline, format, human review) returns accept, reject or unknown, then a sealed and replayable decision.",
    routes: ["POST /v1/contracts", "GET /v1/contracts/{id}/report", "POST /v1/contracts/{id}/audit/start"],
    limit: "Unknown is returned when evidence is missing. It is never rounded to accept.",
    mcp: "ais_contract_report" },
  { id: "economics", name: "Agent Economics", short: "EC", category: "Missions", tags: ["Agent Economics"],
    question: "What did it cost, per validated result?",
    description: "Charges by category, model and attempt, estimated versus billed, failed attempts, budget status and the exact cost per validated item.",
    routes: ["POST /v1/economics/budgets", "GET /v1/economics/jobs/{id}", "GET /v1/economics/compare"],
    limit: "Costs are the charges you record. A charge is never counted twice, but unrecorded spend is not seen.",
    mcp: "ais_job_costs" },
  { id: "failures", name: "FailureBank", short: "FB", category: "Records", tags: ["FailureBank"],
    question: "Has this failure happened before, and what fixed it?",
    description: "Record failures by task, environment, model, method and cause, attach attested resolutions and search within a compatible environment.",
    routes: ["POST /v1/failures", "POST /v1/failures/search"],
    limit: "Search matches the environment you declare. A fix that worked elsewhere is a lead, not a guarantee.",
    mcp: "ais_search_failures" },
  { id: "datasets", name: "Dataset Passport", short: "DP", category: "Records", tags: ["Dataset Passport"],
    question: "Is this exactly the dataset you validated?",
    description: "Server-computed SHA-256 and Merkle root over fixed-size blocks (RFC 6962), licence and personal-data declarations, versions and lineage.",
    routes: ["POST /v1/datasets/register", "POST /v1/datasets/{id}/verify"],
    limit: "Licence and personal-data fields are declarations. The fingerprint proves identity of bytes, not their lawfulness.",
    mcp: "ais_verify_dataset" },
  { id: "experiments", name: "Experiment Vault", short: "EV", category: "Records", tags: ["Experiment Vault"],
    question: "Did this experiment reproduce within tolerance?",
    description: "Experiment manifests, artifact digests, metric series and paired comparisons against a reference within declared tolerances.",
    routes: ["POST /v1/experiments", "GET /v1/experiments/{id}/compare"],
    limit: "Tolerances are yours. A pass means within the declared bound, not scientifically equivalent." },
  { id: "knowledge", name: "Knowledge Expiration", short: "KE", category: "Records", tags: ["Knowledge Expiration"],
    question: "Is the fact your agent relies on still valid?",
    description: "Sources with a version and a time to live, refresh, invalidation, history and point-in-time status, plus the list of expired sources.",
    routes: ["POST /v1/knowledge", "GET /v1/knowledge/expired"],
    limit: "Expiry follows the time to live you set. AIS does not watch the source itself for changes.",
    mcp: "ais_knowledge_status" },
];

export const CATEGORIES: Category[] = ["Products", "Missions", "Records"];
export const CATEGORY_TEXT: Record<Category, string> = {
  Products: "Six products, each with its own API, MCP tools and key scope.",
  Missions: "A mission lists the items to deliver. Coverage, Contract and Economics read the same mission.",
  Records: "Durable, verifiable records your agents can consult before and after acting.",
};

export function entry(id: string) {
  return CATALOG.find(item => item.id === id);
}
