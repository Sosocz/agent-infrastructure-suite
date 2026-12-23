# T47 · What remains useful to capable agents?

Primary sources reviewed through 15 December 2026. This note covers four labs.
See the [companion review](../future-agents/sources.md) for Anthropic, OpenAI, Google DeepMind and Microsoft.
The proposed experiments below are local design proposals. No vendor integration or reproduced lab result is claimed.

## Apple · September 2026

[Shared Selective Persistent Memory](https://machinelearning.apple.com/research/shared-selective-persistent-memory)
describes reusing structured task and tool context while separating reusable programs from changing runtime data.
For Transfer, keep authorized references to the objective, schema, versioned artifacts, constraints and unresolved work.
Avoid retaining hidden reasoning. Change one source version between export and import. Measure invalidated descendants,
unnecessary reruns and bytes retained against a last-k baseline. The [T46 XOR example](../collective/README.md)
shows why ranking individual fields by marginal usefulness can discard a necessary combination.

## Meta · 16 April 2026

[AIRA₂](https://ai.meta.com/research/publications/aira-overcoming-bottlenecks-in-ai-research-agents/)
studies asynchronous workers, selection over repeated experiments and hidden evaluation.
For Topology and Experiment Vault, predeclare a held-out evaluation before scheduler tuning.
Compare fixed worker counts at identical task, cost and deadline limits. Track compute, elapsed time,
incomplete runs and held-out success separately. Our [synthetic schedule comparison](../v2/topology.md)
uses known durations. It cannot predict generalization to real agents.

## NVIDIA · 23 September 2026

The [SWE-Serve technical post](https://developer.nvidia.com/blog/?p=122835) and
[benchmark protocol](https://research.nvidia.com/benchmarks/swe-serve) use unchanged and reference code
to check test quality and include checks through a running serving stack.
For Verify, run the same contract with an unchanged fixture, a known correction and a stale service process.
Compare local unit results with observed behavior at the service boundary. Record the deployed revision
and verifier identity separately. This proposal has no dependency on GPUs or the benchmark's models.

## Amazon · 21 August 2026

[Amazon Science on SOP-Bench](https://www.amazon.science/blog/sop-bench-a-new-benchmark-for-evaluating-ai-agents-on-real-business-procedures)
describes procedure-level evaluation with functioning tools and reference answers.
For Contract, test workflows with an identical final artifact but different required checkpoints.
Report final-state correctness, missing critical steps, duplicated external effects and total cost separately.
A correct final value alone cannot identify which procedure was followed.

## Decision

Prioritize versioned dependency capture, independent observation and predeclared evaluation.
Keep the scheduling estimates separate from measured success. Reuse panels of deterministic fixtures before
connecting a paid provider. The [NVIDIA Mid-Harness page](https://research.nvidia.com/index.php/publication/2026-12_mid-harness-scaling-actions-between-model-and-harness-terminal-agents)
displays 16 December 2026, beyond this review's cutoff. It is excluded from the evidence above.
