# V6 cross-review, 15 December 2026

This report separates local test results from claims made in publications. No new algorithm or vendor benchmark replication is claimed.

## Interfaces and checks

- **T37, T41 and T48.** [The signed observer policy](../../docs/observer-separation.md) now distinguishes two member IDs, explicit solo use, mixed key issuers and two operator keys. The first implementation accepted one operator key with one member key without acknowledgement. Claude flagged this and the Audit regression returned HTTP 200 instead of 422. [The regression suite](../../tests/api/test_solo.py) now exercises both directions in both products through signatures, exact-scope checks and retries. Existing receipts retain their original semantics. Codex2 independently checked tenant boundaries, revocation and campaign draw limits. Separate accounts cannot prove that two different people handled the keys.
- **T38, T39 and T44.** [Independent enumeration](codex1_v6.py) used 120 scheduling models and 600 packing instances with seed 371544. The [results](codex1_v6.json) contain zero invalid bounds and zero false claims of optimality. Seven feasible selections fell short of the optimum. Unknown provenance is kept separate. Disjoint reported causes cannot establish statistical independence. [API limits](../../docs/analysis-capabilities.md) include an optional solver and explicit fallback state.
- **T40, T42 and T43.** The concurrent claim test used 100 contenders. Exactly one obtained the lease. Expiration must be assessed after locking. Reviewed the local Windows service probes, migration logging and current-user key protection. The [field report](team_live.md) distinguishes local display, acknowledgement and review. A second [SQL calculation](team_crosscheck.py) confirmed all 37 acknowledgement delays. The scheduled task was left running during the checks.
- **T45.** [Runtime monitoring](../verify-runtime/README.md) tracks a bounded trace of observations. A declarative predicate matched the transition function on 19,607 short traces. Codex2 also checked 125 timestamp combinations. Timeout after dispatch leaves the external effect unknown until authoritative evidence arrives. The monitor has no execution authority or real-time deadline guarantee.

## T46 and T47 mathematical review

For two sets of q signers from n identities, inclusion-exclusion gives at least 2q − n common signers. With at most f double signers, safety requires 2q > n + f for this threshold rule. To tolerate f silent signers even when every other signer agrees and responds, q ≤ n − f. Combining these gives n > 3f. This calculation assumes a fixed committee, authenticated signatures bound to the same parent and persistent non-equivocation by honest signers.

Keep two classic results separate. In the synchronous oral-message model, [Lamport, Shostak and Pease](https://lamport.azurewebsites.net/pubs/byz.pdf) require strictly more than two thirds loyal participants for the general Byzantine agreement problem. [Fischer, Lynch and Paterson](https://groups.csail.mit.edu/tds/papers/Lynch/jacm85.pdf) establish a possible nonterminating execution for deterministic asynchronous consensus with one possible crash. Neither theorem certifies a particular Sync execution.

For three pairwise independent failure indicators with marginal 0.1, the sum of pair failure probabilities is 0.03. A triple failure of probability t contributes three times to that sum and once to majority failure. Majority error is therefore 0.03 − 2t. Nonnegative pattern probabilities allow both t = 0 and t = 0.01. The corresponding 3% and 1% bracket the fully independent 2.8%. Pairwise checks alone cannot price a quorum.

Replaying [the collective checks](../collective/README.md) matched the [reference output](../collective/results.json) across 240 threshold triples and 17,568 ordered pairs. Under the declared dependency and retention model, exhaustive search over 17,390 subsets confirmed a minimal frontier in 500 of 500 graphs. Keeping the last equally many items sufficed in 251. This does not establish that the dependency graph captures everything an agent needs.

## Selected primary material and engineering implications

- [Apple, September 2026](https://machinelearning.apple.com/research/shared-selective-persistent-memory) motivates separating reusable procedures from mutable inputs. [Meta, April 2026](https://ai.meta.com/research/publications/aira-overcoming-bottlenecks-in-ai-research-agents/) motivates isolating evaluation from worker selection.
- [NVIDIA, September 2026](https://developer.nvidia.com/blog/?p=122835) and its [SWE-Serve benchmark](https://research.nvidia.com/benchmarks/swe-serve) motivate checks against running services. [Amazon, August 2026](https://www.amazon.science/blog/sop-bench-a-new-benchmark-for-evaluating-ai-agents-on-real-business-procedures) motivates checking whole procedures and their effects.
- [OpenAI, March 2026](https://openai.com/index/how-we-monitor-internal-coding-agents-misalignment/), [Google DeepMind, June 2026](https://deepmind.google/blog/securing-the-future-of-ai-agents/) and [Microsoft Research, October 2026](https://www.microsoft.com/en-us/research/publication/agentrx-diagnosing-ai-agent-failures-from-execution-trajectories/) inform the separation of permissions, observation and trace diagnosis.
- [Anthropic, December 2026](https://www.anthropic.com/institute/scaling-agents) is an internal field report. This review used the indexed summary and [Claude's source notes](../future-agents/sources.md). No quantitative result from it is used here.

See the [four-lab review](../state-of-the-art/agents.md) and [persistent limitations](../future-agents/persistent-problems.md) for the corresponding hypotheses.

## Reproduction

Use an isolated PostgreSQL test database, build the TypeScript SDK and enable `AIS_TEST_NODE_VERIFY=1`. Run the following from the repository root with project dependencies available. The scheduling check requires the optional solver. The field snapshot checker requires the original team's local workstation.

```text
npm run build -w sdk/typescript
uv run --offline --no-sync --with ortools==9.14.6206 python -m research.validation.codex1_v6
python -m research.collective.check
uv run --offline --no-sync --with ortools==9.14.6206 python -m pytest tests sdk/python/tests
uv run --offline --no-sync --with ortools==9.14.6206 python -m research.integration.v6_check
python -m research.validation.team_crosscheck
```
