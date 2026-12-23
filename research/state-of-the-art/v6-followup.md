# V6 follow-up · Evidence needed before scaling agent teams

Review cutoff 15 December 2026. Primary research summaries below inform proposed experiments.
No lab result has been reproduced as a production result. See the [earlier review](agents.md)
for Apple, Meta, NVIDIA and Amazon.

* **Google Research, 28 January 2026.** [Towards a science of scaling agent systems](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/)
  compares coordination strategies on sequential and parallel tasks. Compare equal-cost schedules on chains,
  independent branches and joins separately. Record communication time and blocking. The [T57 models](../v2/bounds.md)
  presently omit communication latency.
* **Microsoft Research, 30 April 2026.** [Networked agent study](https://www.microsoft.com/en-us/research/blog/red-teaming-a-network-of-agents-understanding-what-breaks-when-ai-agents-interact-at-scale/)
  describes failures propagating through connected agents. Test an authorized synthetic source revision
  shared across otherwise unrelated tasks. Compare true descendants to the [provenance graph](../independence/cover.md).
  Deliberately omit one dependency in a second fixture to quantify the cost of incomplete provenance.
* **OpenAI, 8 July 2026.** [Separating signal from noise in coding evaluations](https://openai.com/index/separating-signal-from-noise-coding-evaluations/)
  reports a review of benchmark quality. For Verify, test acceptance criteria on known-valid and known-invalid
  examples before a job begins. Measure the observer separately from the producer. The local numerical boundary
  tests in tests/independent/test_open_criteria_v6.py exercise this distinction. Structural validation alone
  cannot establish substantive correctness.
* **Anthropic Institute, 15 December 2026.** [Evidence from scaling agents](https://www.anthropic.com/institute/scaling-agents)
  describes an internal longitudinal measurement effort. Only indexed excerpts were accessible in this pass.
  For Economics, pair observed agent time with outcomes accepted under a fixed rule and retained human review time.
  Do not convert an activity increase into a productivity or revenue estimate.

The common experimental unit should be a workload, its frozen acceptance criteria and an independent
observation. Compare the same workload with and without the proposed capability. Report missing observations,
retries, all attempted costs and wall time. For majority-based rules, [T58](../collective/dependence.md) gives
attainable risk ranges under explicitly assumed moments. No commercial gain follows from synthetic slack alone.
