/** Generated from research/program/matrix-t98.json (T98): levels unchanged, texts translated into English. */
export const SCALE = {
 "0": "absent",
 "1": "specification",
 "2": "prototype",
 "3": "complete implementation",
 "4": "integrated in AIS",
 "5": "reproducible experimental validation",
 "6": "security, performance and resilience qualified",
 "7": "representative external missions",
 "8": "commercial readiness"
} as const;

export const CONCEPTS = [
 {
  "id": "01",
  "nom": "Advanced Verify",
  "état": "partial",
  "niveau": 4,
  "limite": "Measure unresolved and double effects after failure with a consenting external provider.",
  "reste": "Test the effect attestation of a cooperating provider and the unknown mode.",
  "produits": [
   "Verify"
  ]
 },
 {
  "id": "02",
  "nom": "Recheck",
  "état": "complete",
  "niveau": 4,
  "limite": "Field use; facts remain declared by the publisher.",
  "reste": "Measure re-evaluation on a field stream with revisions.",
  "produits": [
   "Audit"
  ]
 },
 {
  "id": "03",
  "nom": "Signal",
  "état": "partial",
  "niveau": 5,
  "limite": "No push; consumers poll. Feed limited to 2048 events per feed.",
  "reste": "Qualify Signal v2 at scale, under row-level security and heavy load.",
  "produits": [
   "Audit"
  ]
 },
 {
  "id": "04",
  "nom": "Preview",
  "état": "complete",
  "niveau": 4,
  "limite": "Declared dependencies and scenarios only; Grants disclose a state and confer no authority to execute; External provider dry-run parity pending",
  "reste": "Compare verdicts with operations declared by a cooperating provider.",
  "produits": [
   "Audit",
   "Sync"
  ]
 },
 {
  "id": "05",
  "nom": "Correctable web of conclusions",
  "état": "complete",
  "niveau": 5,
  "limite": "One organization per graph. Source truthfulness remains declared. A cycle between conclusions is refused.",
  "reste": "Measure beyond 10,000 conclusions and on real revisions.",
  "produits": [
   "Audit"
  ]
 },
 {
  "id": "06",
  "nom": "Observation contract",
  "état": "complete",
  "niveau": 4,
  "limite": "Declared finite model; No causal identification",
  "reste": "Test contracts on observed hypotheses and budgets.",
  "produits": [
   "Audit",
   "Topology"
  ]
 },
 {
  "id": "07",
  "nom": "Global knowledge network",
  "état": "partial",
  "niveau": 5,
  "limite": "Three processes on one machine. An issuer that lies consistently is not detected. No automatic discovery of issuers.",
  "reste": "Pilot between two real organizations on two networks.",
  "produits": [
   "Transfer",
   "Audit"
  ]
 },
 {
  "id": "08",
  "nom": "Information production",
  "état": "partial",
  "niveau": 4,
  "limite": "Exact text equality, no numeric tolerance. AIS compares two declared readings and measures nothing itself. No automatic purchase or dispatch.",
  "reste": "Try real, independent sensors or sources.",
  "produits": [
   "Audit",
   "Sync"
  ]
 },
 {
  "id": "09",
  "nom": "Shared observations",
  "état": "complete",
  "niveau": 4,
  "limite": "Explicit mutual consent for trial aggregates only",
  "reste": "Measure the value of consensual pooling on comparable cohorts.",
  "produits": [
   "Audit"
  ]
 },
 {
  "id": "10",
  "nom": "Knowledge compression",
  "état": "partial",
  "niveau": 5,
  "limite": "Questions built on the Python standard library. The answer quality of a large model is not measured.",
  "reste": "Measure mission success and total cost with a real model.",
  "produits": [
   "Transfer"
  ]
 },
 {
  "id": "11",
  "nom": "Collective computation",
  "état": "partial",
  "niveau": 5,
  "limite": "Declared integer arithmetic. The gain depends on repeated expressions. A plain cache is faster when proof and replay are not needed.",
  "reste": "Extend exact replay to other kinds of computation.",
  "produits": [
   "Verify"
  ]
 },
 {
  "id": "12",
  "nom": "Private knowledge",
  "état": "partial",
  "niveau": 5,
  "limite": "Inputs are not verified: a participant can distort the total. No external cryptographic review. The host can interrupt a round or publish a false total.",
  "reste": "Have a cryptographer review the protocol, then try it between real organizations.",
  "produits": [
   "Transfer"
  ]
 },
 {
  "id": "13",
  "nom": "Agentic DNS",
  "état": "partial",
  "niveau": 4,
  "limite": "Names are set at creation and belong to one workspace. Availability is declared, not guaranteed. Finding an agent grants no rights.",
  "reste": "Try between two real organizations.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "14",
  "nom": "TCP for attention",
  "état": "partial",
  "niveau": 5,
  "limite": "Simulated load. Priority 9 waits longer under overload.",
  "reste": "Measure with people who really answer.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "15",
  "nom": "Agentic CDN",
  "état": "partial",
  "niveau": 5,
  "limite": "Failures simulated on one machine. No regional deployment.",
  "reste": "Measure between real regions.",
  "produits": [
   "Transfer"
  ]
 },
 {
  "id": "16",
  "nom": "Agentic OS",
  "état": "partial",
  "niveau": 5,
  "limite": "Logical control on one authoritative PostgreSQL database; No worker execution or OS sandbox; Bounded concurrent histories and single-cluster measurements; no equivalence between Sync writes and Flow",
  "reste": "Qualify distributed Flow with consistent visibility under partition.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "17",
  "nom": "Agentic virtualization",
  "état": "partial",
  "niveau": 4,
  "limite": "Logical control in one PostgreSQL database. AIS does not run agents or isolate their system.",
  "reste": "Connect an isolated execution environment.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "18",
  "nom": "Resource lifecycle",
  "état": "partial",
  "niveau": 4,
  "limite": "The manager declares what exists. No automatic deletion, no connector to a hosting provider.",
  "reste": "Connect a real provider inventory.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "19",
  "nom": "Mission replay",
  "état": "complete",
  "niveau": 4,
  "limite": "Replays the AIS journal and the decision, not the model's or the provider's execution.",
  "reste": "Test a real provider divergence.",
  "produits": [
   "Verify",
   "Audit"
  ]
 },
 {
  "id": "20",
  "nom": "Multilateral exchanges",
  "état": "partial",
  "niveau": 4,
  "limite": "One indivisible active lease per participating agent; strict submitted preferences; Single tenant workspace and database; No payment, guarantee of participation or market clearing",
  "reste": "Validate exchanges in a real team, measuring cost and delays.",
  "produits": [
   "Sync"
  ]
 },
 {
  "id": "21",
  "nom": "Graduated autonomy",
  "état": "partial",
  "niveau": 5,
  "limite": "Simulation. Under drift, the 30-successes rule costs less (3,450 against 4,650). The acting system must require the permit.",
  "reste": "Pilot with a real executor and observed results.",
  "produits": [
   "Audit"
  ]
 },
 {
  "id": "22",
  "nom": "Latent interoperability",
  "état": "experimental",
  "niveau": 2,
  "limite": "No advantage shown over sending the text or the answer in any of the six pairs tested. AIS checks integrity, not meaning.",
  "reste": "Find a task where the method beats direct sending. Otherwise keep it experimental.",
  "produits": [
   "Transfer"
  ]
 }
] as const;
