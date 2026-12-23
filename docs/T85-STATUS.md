# T85 local consolidation

Two independent builds produced identical client and server ZIPs. The archived T85 pair passed 39 pilot checks on PostgreSQL 17 with a restricted runtime login. The pilot ran from extracted archives outside the checkout, on a fresh database and then on persisted T78 data. It also checked the public Flow digest validation, old effect replay and shared TypeScript/REST/MCP/Python workflows. Consolidation passed 939 Python tests and 12 TypeScript tests.

| Workflow | Evidence |
| --- | --- |
| Discover providers and view live reservations with existing epochs | [API and limits](T83-C1.md), [load cases](../research/program/results/t83-reservation-flow-perf.json) |
| Create a Sync observation task from a stored Audit plan | [API and evidence](T84-C1.md), [cost of one extra read](../research/program/results/t84-observation-plan-perf.json) |
| Stratified allocation under fixed declared costs and variance limits | [API and solver states](T85-C1.md), [exact comparator](../research/program/results/allocation-t85.json) |
| Private observer and HTTP WebMonitor in the Python package | [Codex3 validation](T84-C3-WEB.md), [network measurements](../research/program/results/t84-web-monitor.json) |
| Flow permissions, workloads and sequential Pulse | [independent invariants](../research/validation/c2-flow-v2.md), [runtime and workloads](T82-C3.md) |

Quota striping and multi-cluster Flow remain experiments. The measured quota prototype reduced one SQL bottleneck and did not improve total throughput reliably. Sync reservations and Flow operations have distinct epoch, renewal and reclaim semantics; the T83 projection remains read-only. The latest latent experiment did not beat the stronger classical baseline in any directed pair.

The published contract for allocation is manager-only within the Audit module. The archived guide's wording about read access should be read in that context. The working guide now identifies the manager role explicitly. The archives and references from T78 and T79 remain available.
