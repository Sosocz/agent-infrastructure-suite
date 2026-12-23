# V2 reference and V6 implementation index

* Run python -m research.v2.reproduce to compare R4 and R5 with their supplied JSON. [Recorded results](reproduced.json)
  concern the reference programs. They do not measure production behavior.
* [Topology](topology.md) compares a single agent, earliest finish and CP-SAT with and without a feasible hint.
  [T57](bounds.md) adds a pooled capacity relaxation, critical-path schedules and current fallback bounds.
* [T56](../independence/cover.md) compares the cover certificate and mask DP with CP-SAT.
* [T55](../validation/release-v6.md) records the first-delivery reservation regression on PostgreSQL.
* [Independence](../independence/README.md) bounds disjoint recorded origins and traces failed sources.
* [Collective reliability](../collective/README.md) checks quorum assumptions, correlated errors and Transfer context.
* [Research notes](../state-of-the-art/agents.md) and [companion review](../future-agents/sources.md) distinguish
  published work from local tests.
* [Verify and Audit validation](../validation/assurance-v6.md) uses local PostgreSQL. [Runtime](../verify-runtime/README.md)
  monitors reported events. Production authorization and execution remain the responsibility of connected systems.

The solver is optional. This directory is research material outside the release source allowlist.
No third-party service or production release is certified by these experiments.
