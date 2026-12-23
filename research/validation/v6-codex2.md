# AIS V6 · Independent follow-up, 15 December 2026

The final local suite passed 367 tests in 62.81 s with three SWIG binding deprecation warnings.
Run uv run --offline --locked --extra topology --extra observer --extra remote python -m pytest tests sdk/python/tests
with DATABASE_URL and TEST_DATABASE_URL pointing to the same disposable PostgreSQL _test database,
AIS_TEST_NODE_VERIFY=1 and a built TypeScript SDK. The offline cache must already contain the pinned wheels.
The original report selection also passed together with eight new regression tests, 149 in total, after
the updated dependency inventory was available. These counts overlap.

The independent [counter-check](engines_counter.py) was rerun without changing the historical JSON.
check_topology(400, seed=39) gave 266 optimal and 134 infeasible, no mismatch. For
check_independence(300, seed=45, large=True), all 300 optimality claims matched exhaustive enumeration.
This second family has only a few canonical sources per graph and favors the small-mask exact method.

## What changed

* [Sync F-V6-01](release-v6.md) reproduced a first delivery after lease turnover on the reviewed archived
  module with a dedicated PostgreSQL database. The previous behavior returned 200 and lost both leases.
  The fenced API returned 409 and preserved both. The new renewal policy rotates the epoch even for an
  active holder. Preserve the original receipt for each path. The live supervisor was restarted by Codex1.
* [Independence T56](../independence/cover.md) now returns a transversal and a bounded exact method.
  On the supplied seed, CP-SAT confirmed summed upper slack 2141 → 192 → 0. For the sparse family 44/48
  problems still had a nonzero interval. These are bounds on recorded sources.
* [Topology T57](../v2/bounds.md) uses cost-aware schedules and a pooled-capacity price. These supply an
  objective bound even on a feasible fallback after a solver timeout. Optimality is not implied by feasibility.
* [Collective reliability T58](../collective/dependence.md) includes exact attaining distributions and comparisons
  with GLOP. [Related publications](../state-of-the-art/v6-followup.md) motivate experiments on separate workloads.
* The independent [Verify checks](../../tests/independent/test_open_criteria_v6.py) reproduce the importance of exact
  decimals at the decision boundary. A binary float rounded 1.00000000000000001 down to the allowed maximum 1.
  The new observer distinguishes it, handles 1e-5000, and preserves integer-valued decimal representations.
  It requires trusted input plans and observation environments. It cannot certify meaning from structure.
* The [gateway check](../../tests/independent/test_remote_v6.py) used synthetic secrets, the actual MCP handler,
  and a mock upstream. It confirmed the upstream receives its own key and no incoming cookie or authorization
  header. A second test used the official MCP Python client on local TCP. This private, single-principal
  evaluation does not establish public OAuth support or compatibility with proprietary clients.

## Additional pricing experiment, research only

The [experiment](../v2/agent_prices.py) relaxes one capacity inequality per agent instead of pooling all slots.
For each nonnegative integer price p_a and scale L=65536, the following lower bound is valid.

    ceil((Σ_i min_a (L c_ia + p_a t_ia) − D Σ_a p_a) / L)

Indeed the weighted total duration assigned to each a is at most D p_a. Summing and taking independent minima
can only lower the resulting bound. GLOP proposes prices by maximizing the continuous dual with an auxiliary
variable per minimum. Round the prices, clip below at zero and recompute the displayed bound using Python
integers. A floating-point solver status is never used as a certificate. Equal prices reproduce the T57 pooled
bound exactly, so the better of these two certificates cannot weaken it.

Run uv run --offline --locked --extra topology python -m research.v2.agent_prices.
[Recorded price vectors](../v2/agent-prices.json) can be checked without trusting GLOP.
For 48, 96 and 128 tasks, the cost floor increased from 289 to 296, 760 to 781 and 911 to 931.
The 8- and 20-task cases were unchanged. On the seed-571 small-shop comparison, 124 of 150 instances
were feasible. Only one of those 124 improved, and none exceeded the exact cost optimum.
For four unit jobs sharing one free agent and one agent at cost 10 per task, deadline 2, the pooled bound
is zero. The individual bound proves cost at least 20, which two jobs per agent achieve.
The limited gains on small graphs and additional solver work justify keeping this option experimental.

## Local delivery checks

Two in-memory reconstructions of the source bundles matched the files in dist/v6-reviewed byte for byte.
The client ZIP contained 43 entries including SHA256SUMS, the server ZIP 78. Internal SHA-256 files, ZIP
checksums, unique paths, expected file types, private-key patterns and credential-bearing URLs were checked.
The outer digests matched dist/v6-reviewed/SHA256SUMS. Scanning is limited to known patterns.
The unfiltered historical ZIP must stay private.

After extraction into distinct new directories, uv used its offline cache and the bundled locks.
The client group imported both SDK and MCP integration modules. The server profile loaded 109 OpenAPI paths
and solved a one-task problem optimally without starting the application server. The integration suite used
a separate test database. Docker image construction, external agents, commercial performance, full dependency
license clearance and deployment are outside these results.
