# Independence and Topology

## Fixed graph risk

Use a Topology manager key with `ais_topology_fixed_risk`, POST `/v1/topology/fixed-risk`, Python `fixed_risk` or TypeScript `fixedRisk`.

```json
{"request_id":"risk-1","graph":{"a":[],"gate":["a"],"b":["gate"]},"sources":["a"],"effects":["b"],"risks":{"gate":71}}
```

The example gives a worst-case open path probability of 71 parts per million under the declared assumptions. Risks are upper bounds for binary failures on one trace population. The fixed graph must include every route to an effect. Uncontrolled nodes are open. A route with no gate returns unguarded_path and one million ppm. The minimum weighted vertex cut gives a witness, capped at one million ppm. A changed graph or risk changes the revision. No dispatch permission or empirical reliability estimate follows. Use distinct request IDs across scheduling and risk. Existing result retrieval, quotas, solver admission limits and optional solver requirements apply.

A manager key with the respective product grant can create a result. A manager or reader with the same grant in that organization can retrieve it. Both commands use a stable request_id per key. A repeat with identical input returns the saved result with no new monthly debit. Changing the input under the same ID returns HTTP 409. Save the original inputs separately. The service stores the input digest and the result, including identifiers in that result.

## Check common causes

Call `ais_independence_analyze` or POST `/v1/independence/analyze`.

```json
{"request_id":"causes-1","graph":{"p":["x"],"q":["x","y"],"r":["y"],"s":["missing"]},"origins":{"x":"A","y":"B"},"evidence":["p","q","r","s"]}
```

For new results, check that every eligible proof intersects the reported `hitting_set` and that the selected proofs have pairwise disjoint origins. Before exact search the upper bound is the smaller of `cardinality_bound` and the size of that cover. The `method` field identifies bounds, enumeration or a bounded mask DP. A smaller upper bound can result from exact search. Saved results retain their original format.

The method `components` sums witnesses and bounds across disconnected provenance groups. Each group uses
the existing bounded solver. This can close a global gap without an external solver.

The pair p and r uses disjoint recorded origins. q overlaps both. s has an unknown ancestor. Optional failed is a list of canonical origin values. The response distinguishes affected evidence from evidence of unknown provenance. Check lower, upper and optimal for the packing result. It cannot establish probabilistic independence or the truth of a claim. Use `ais_independence_result` or GET `/v1/independence/{id}` to read it again.

## Plan a bounded task graph

Call `ais_topology_solve` or POST `/v1/topology/solve`.

For at most four mutually independent tasks with at most 64 possible assignments, the local engine can enumerate
the assignments exactly. The result uses `solution_source=assignment_enumeration`. Other task graphs use CP-SAT
with the same declared cost and makespan objective.

```json
{"request_id":"plan-1","tasks":{"a":{"parents":[],"options":{"x":{"duration":2,"cost":2},"y":{"duration":1,"cost":3}}},"b":{"parents":["a"],"options":{"x":{"duration":2,"cost":5}}}},"deadline":3,"budget":8}
```

A must run on y to meet the deadline. The declared minimum cost is 8 with a makespan of 3. Use integer time and cost units consistently. Each agent has one slot. Scheduling never starts an agent. The API gives the solver one second and returns its status, bounds and gap when available. Only optimal certifies an optimum of the declared deterministic model. Empirical probabilities are absent. An unknown solver_status means CP-SAT did not settle the question. A valid fallback witness can still give feasible status. Check solution_source for earliest_finish or cost_aware. The analytical lower bound combines the minimum critical path, pooled workload and a capacity price. A feasible witness allows a relative objective gap to be reported even when CP-SAT returns UNKNOWN. A gap does not imply a solver proof of optimality. Old records may omit these bounds. HTTP 503 indicates the optional solver is unavailable. Use `ais_topology_result` or GET `/v1/topology/{id}` to recover a saved result.

The historical experiments used OR-Tools CP-SAT 9.14.6206. The current lock uses 9.15.6755 with Protobuf
6.33.6 to address the Protobuf recursion-depth vulnerability (CVE-2026-0994). Use
`uv sync --locked --extra topology` or build the Dockerfile with `--build-arg AIS_PROFILE=topology`.
The default image keeps the solver optional. The transitive dependencies and wheel hashes are in uv.lock.
Local comparison results are in the quality evidence directory. Existing source and image evidence for
9.14.6206 remains historical.

Two transaction-scoped PostgreSQL advisory slots limit concurrent solves per database, including one per organization. Saturation returns HTTP 429 without waiting for a slot. Retrieve a committed result by retrying the exact request. Identical request IDs may still wait on the idempotency lock. The transaction remains open during the solve to keep locking, billing and recording atomic. The one-second solver parameter does not bound parsing, model construction or end-to-end latency.

## Qualification of a fixed quorum

POST `/v1/independence/quorum`, Python `client.qualify_quorum(payload)`, TypeScript
`client.qualifyQuorum(payload)` and MCP `ais_independence_qualify_quorum` evaluate
the same declared model. Supply `request_id`, `graph`, `origins`, `evidence`,
`quorum`, `domain_failures` and `individual_failures`. The provenance format matches
`independence/analyze`. The quorum and individual failure budget cannot exceed the
number of witnesses. Invalid inputs return HTTP 422. Results use the existing
Independence permissions, metering, idempotency and saved-result endpoint.

For n distinct witnesses, let M be the maximum number affected by at most t failed
declared domains, plus b additional individual failures, capped at n. The model
requires all unaffected witnesses to be correct, available and concordant about
the same proposition, revision and validity scope. `anti_capture` means M < q.
`available` means n − M ≥ q. `qualified` requires both conditions. These claims
depend on complete declared causes and distinct witness identities. Network
delivery and the truth of the proposition require separate evidence.

The engine enumerates domain unions with bitsets. Domains with identical effects
on the fixed witness set share one representative. This preserves the maximum
union under an at-most-t failure budget. The maximum union observed is a feasible
lower bound. The sum of the t largest incidence cardinalities, capped at n, is an
upper bound. Adding b and capping at n preserves both bounds. Exhausting the search
or closing the interval gives `status=exact`. Otherwise `status=bounded` retains
the certified interval. An undecided comparison returns null. Incomplete ancestry
returns `status=incomplete_provenance` with null qualification fields.

Each result includes its budgets and assumptions. `can_execute=false` holds for
every outcome. The 462-pattern synthetic Astra grid reproduces 311 patterns with
a feasible anti-capture selection and six with both properties for q=3, t=1, b=0.
The grid evaluates the declared model. Independent randomized and API tests are
in `tests/independent/test_quorum.py` and `tests/api/test_quorum_api.py`.

## Finite observation planning

POST `/v1/audit/observation-plan` and Python `client.plan_observations(payload)`
compare contingent observation plans under a caller-supplied finite joint law.
Read a saved result with GET `/v1/audit/observation-plan/{id}` or
`client.observation_plan_result(id)`. Existing Audit permissions, metering,
transactional recording and solver admission apply. Exact retries replay the
saved result. A changed payload under the same request ID returns HTTP 409.

Supply `request_id`, `unit`, `worlds`, `costs`, `budget` and `horizon`. Each world
has a unique `name`, a positive integer `weight`, nonnegative integer `losses`
for every decision and an `outcomes` value for every observation. Costs are
positive integers. Losses, costs and the path budget share the explicit `unit`.
World probability equals its weight divided by the total weight. Correlated
observations and observation pairs with complementary value are represented by
their joint outcomes across worlds. The input must describe their full support.

For each remaining support, the engine compares stopping at the best expected
terminal loss with each affordable observation. The latter pays its cost and
the conditional expected optimal continuation. Remaining budget decreases on
every branch, so the cap constrains each path. The recurrence follows the Astra
V4 value-of-information prototype and uses rational arithmetic. The returned
policy minimizes expected terminal loss plus expected observation cost within
the supplied horizon. This objective can trade coverage against loss and cost.
The model does not impose an empirical failure-rate constraint.

`expected_loss_by_decision` exposes the expected loss of every hypothetical
decision under that same joint law. It supports explicit comparisons of the
declared alternatives. Identification of causal effects requires additional
assumptions and observations.

Limits per input are 128 worlds, 16 observations, 16 decisions and four
observation steps. `max_states` bounds admitted search states, from 1 to 65536.
If the search exceeds that budget, `status=state_limit` and `tree=null` preserve
the prior-risk explanation. A complete search returns `status=optimal`, exact
rational strings for risk and expected cost, a maximum path cost and a
contingent tree. `net_information_value` subtracts observation cost from the
reduction in terminal loss. `perfect_information_value` bounds that reduction
under the supplied law.

`scope=declared_finite_joint_distribution` and `can_execute=false` accompany
every response. Probabilities and losses require calibration on the intended
population. A simulated decision leaf grants no permission and establishes no
external fact. The independent tree oracle in
`tests/independent/test_observation.py` checks randomized joint laws and an XOR
example where each isolated observation has zero decision value but the pair
has positive net value. PostgreSQL scope and replay tests are in
`tests/api/test_observation_api.py`.

## Sequential monitoring of an observed success floor

POST `/v1/audit/drift` replays one ordered observation stream with fixed
`target_ppm` and `risk_ppm`, both strictly between zero and one million.
Each observation contains a distinct `unit` and an `outcome` equal to true,
false or null. Up to 512 observations are supported. Null outcomes remain
missing and contribute no betting factor. Python exposes `assess_drift(payload)`
and `drift_result(id)`. GET `/v1/audit/drift/{id}` reads a saved Audit result.

For a fixed success floor p, the null requires E[X_t given the observed past] ≥ p
for each counted observation. For c in {1/4, 1/2, 3/4}, set λ=c/(1−p) and multiply
capital by 1+λ(p−X_t). This factor is nonnegative. Its conditional expectation
under the null is at most one. Each capital product starts at one, as does
their equal-weight mixture E_t. Ville's inequality gives
P(sup_t E_t ≥ 1/α) ≤ α. The engine uses exact rational arithmetic and retains
the first crossing even if capital subsequently decreases. The anytime
p-value upper bound is min(1, 1/max_t E_t).

The guarantee requires a target and error budget fixed before observations,
predictable inclusion, fixed outcomes for distinct units and one stream without
post-hoc selection or resets. The calculation API reports these assumptions.
It does not enforce a prospective registration ledger. Selecting the target
after inspecting outcomes or combining independently restarted tests requires
separate error control. Corrected or delayed outcomes require an admissible
observation protocol. The conditional null must hold for the counted stream.
Missing outcomes give no guarantee about the unobserved population.

`alert=true` rejects the specified floor under those assumptions. It identifies
neither a causal change nor a degraded model version. `can_execute=false`
accompanies every result. An exhaustive probability-tree oracle verifies the
false-alarm bound for an adapted null in `tests/independent/test_drift.py`.
REST scope, idempotency and SDK checks are in `tests/api/test_drift_api.py`.
The approach reuses standard test-supermartingale and mixture arguments from
Howard et al. and Waudby-Smith and Ramdas. [Confidence sequences](https://arxiv.org/abs/1810.08240), [betting for bounded means](https://arxiv.org/abs/2010.09686).

## Shared integer computations and output-specific packets

POST `/v1/audit/computation` evaluates `values`, `nodes` and requested `outputs`
with a `request_id`. A node declares `operation` as sum, product, min, max, or a bitset operation (bit_and, bit_or, bit_xor on nonnegative masks),
or one whose operand order counts (difference, quotient and remainder rounded as in Python, equal, less, and select: condition, value if not zero, value otherwise),
and a nonempty `parents` list. Repeated parents preserve operand multiplicity.
Python exposes `evaluate_computation(payload)` and `computation_result(id)`.
GET `/v1/audit/computation/{id}` reads a saved computation under Audit permissions.

The engine validates the complete DAG, retains the ancestor closure of requested
outputs, and evaluates that closure in topological order. Constants and operations
receive structural hashes. Operation hashes include the operation and parent
hashes, sorted for the commutative operations and in the declared order for the others, preserving multiplicity.
A division by zero refuses the whole request, even inside the branch a select does not take: both are evaluated.
Identical expressions within one request share an exact integer result. This
provides a batch computation primitive for explicitly supplied inputs.

`outputs` contains decimal strings, preserving exact integers in JavaScript
clients. `expression_sha256` identifies the structure of each output computation.
To bind artifact bytes, compute their separate content digest. `operations_evaluated`
and `operations_reused` count arithmetic nodes. The response includes a `packet`
containing the original constants and nodes needed for the requested outputs.
Submitting that packet as a fresh computation reproduces the same exact outputs
and expression hashes. This preserves the requested arithmetic tasks. Other
tasks may require inputs omitted from the packet.

Limits per request are 512 input values, 512 arithmetic nodes, 8192 parent
references, 32 operands per node and 128 requested outputs. Inputs are integers
between −10⁹ and 10⁹. `max_result_bits` limits retained values and results from
1 to 4096 bits. Product evaluation handles zero before bounded intermediate
multiplication. Exceeding the bound returns HTTP 422 and rolls back recording.

`scope=caller_supplied_integer_dag` and `can_execute=false` accompany the result.
The engine evaluates the explicit arithmetic model. Data provenance, access to
external inputs, cross-organization reuse and natural-language fidelity require
their own contracts. `input_bytes` and `packet_bytes` use the same compact JSON
serialization. They measure representation size for this typed task. Independent
recursive arithmetic, repeated operands, packet replay and bit limits are checked
in `tests/independent/test_computation.py`. PostgreSQL, idempotency and tenant
isolation are checked in `tests/api/test_computation_api.py`.

POST `/v1/audit/compact-computation` accepts the same payload and stores a separate
receipt namespace. GET `/v1/audit/compact-computation/{id}` retrieves it. The
optional compact evaluator interns exact operation/parent identities, preserving
repeated operands. A digest collision cannot merge distinct arithmetic nodes;
structural SHA-256 values remain the external expression identifiers. The source
packet, digest contract and original algorithm of `/audit/computation` are preserved.

The compact receipt supplies a valid integer DAG `packet` with one representative
per retained distinct expression and an `output_aliases` map. Re-evaluate the
packet through the ordinary computation route and look up each original output
by its alias. Both values and expression hashes reproduce. `transport_bytes`
includes the packet and alias map, while `source_packet_bytes` measures the
ordinary ancestor-closure packet. The compact route is optional: on DAGs with
little sharing, encoding and compression gains may vanish. The benchmark in
`research/program/results/computation-t88.json` compares four fixed designs
with the original evaluator, ordinary node memoization and zlib level 9.

## Stratified observation allocation

POST `/v1/audit/allocation` accepts a `request_id`, integer `budget`, cost `unit`,
and `strata` keyed by stratum identifier. Each stratum declares a positive `weight`,
`current` count, `maximum`, positive `unit_cost`, and optional `variance_upper_ppm`
(default 250000, the Bernoulli variance ceiling). Counts range up to 10000 and up
to 64 strata are accepted. Budget and cost units are abstract caller inputs.
GET `/v1/audit/allocation/{id}` retrieves the saved Audit receipt.

For fixed independent samples, the objective is the upper bound on the variance
of a weighted stratified mean, `sum((w_h/sum w)^2 * variance_upper_h/n_h)`. Existing
counts are sunk costs. At least one unit per stratum is mandatory. The variance
ceiling must hold in each stratum. A plan with insufficient mandatory budget is
`infeasible`. The returned counts are advisory and `can_execute=false`.

For equal costs, ordering decreasing marginal variance reductions gives an exact
integer optimum. With unequal costs, a fractional knapsack relaxation bounds the
optimal variance from below, and a feasible integer allocation bounds it above.
The engine attempts an exact Pareto-pruned dynamic program over cost and variance.
The `max_transitions` limit (default 100000, maximum 1000000) bounds that search.
An incomplete search returns `bounded`, a feasible allocation, and the certified
optimality gap. `optimal` means the declared objective is solved exactly. All
scores and bounds are rational strings. Adaptive resampling or outcome-dependent
stopping needs a separate inference method (such as the prospective Pulse monitor).

The classic exact integer allocation method is discussed by [Wright, US Census
Bureau, 2014](https://www.census.gov/library/working-papers/2014/adrm/rrs2014-07.html).
The independent tests compare against all feasible allocations for 250 small
synthetic instances, including bounded searches. The benchmark against classical
exact budget-indexed DP is in `research/program/results/allocation-t85.json`.
The equal-cost engine is faster on the three measured sizes; the heterogeneous
DP has mixed timing results. Neither the variance score nor the benchmark asserts
an improvement in observed model accuracy.

## Prequential passive failure prediction

POST `/v1/audit/prediction` accepts `request_id`, declared `features`, ordered
`history`, optional `queries`, and optional `window_size`. Each historical row
contains `unit`, `signals` and a nullable Boolean `failed`. A query contains
`unit` and `signals` without an outcome. GET `/v1/audit/prediction/{id}` retrieves
the saved result under Audit permissions.

The Pulse prediction engine uses the Krichevsky–Trofimov Bernoulli predictive
`(failures + 1/2)/(counted + 1)`. It combines a global expert, one expert per
declared categorical signal, and a joint-context expert when multiple signals
are present. A second family uses only the last `window_size` counted outcomes
in each context (default 32, optional). The family and uniform prior are fixed
for the entire replay.

Each historical unit is forecast before updating with its supplied outcome.
Unknown outcomes and future queries do not update any counts. Signal values
must be available before the outcome, and chronological order is supplied by
the caller. This is a declared-history replay, with no automatic model call.

Each expert's sequential likelihood is retained as an exact rational. With M
experts and uniform prior, the mixture likelihood is the arithmetic mean of
their likelihoods, hence at least the best expert's likelihood divided by M.
The cumulative logarithmic loss of the unrounded mixture exceeds the best
included expert's loss by at most log(M), for any counted binary outcome
sequence and any prefix. This is a prediction regret statement, not an assurance
of calibration or a confidence interval. Returned probabilities are rounded to ppm.
Log loss, Brier score and calibration bins are descriptive on the supplied history.

The fixed-window experts improve the synthetic abrupt-shift benchmark relative
to the expanding-only mixture. The best individual window predictor still wins
on that regime, and the expanding-only global expert wins on the stationary
regime. Results for both families and classic baselines are in
`research/program/results/pulse-prediction-t86.json`. No real mission forecasting
accuracy has been established by these synthetic experiments. Background on KT
sequential prediction is available in [MIT's Information Theory course notes,
section 9.5](https://ocw.mit.edu/courses/6-441-information-theory-spring-2016/5d8f16adc3385c9ff2975b121bd620e4_MIT6_441S16_course_notes.pdf).

## Finite adaptive psychometric testing

POST `/v1/audit/adaptive-test` accepts an explicit discrete ability prior (2–64
distinct `ability_milli` points with positive weights), up to 16 items, optional
already `observed` Boolean responses, remaining integer `budget`, cost `unit`,
`horizon` (0–4) and optional `max_states`. Each item specifies cost and either
`kind=2pl` with `difficulty_milli` and optional `discrimination_milli` (Rasch
when fixed at 1000), or `kind=table` with one `success_ppm` per ability point.
GET `/v1/audit/adaptive-test/{id}` reads the saved Audit result.

The generated logistic probabilities are quantized and returned with the
receipt. The declared quantized conditional law is the exact law used by the
engine. Given conditionally independent responses, it updates the discrete
posterior with integer likelihood masses and common-factor cancellation. The
Bayes estimator is the posterior mean in logits and its expected squared error
is the posterior variance in squared logits. The dynamic program minimizes
expected terminal variance under the hard budget on every path. Items cannot
repeat. Expected cost breaks equal-variance ties. The result includes a branching
policy, expected and worst path costs, posterior masses and exact rational risk.

The state limit (default and maximum 65536) returns `bounded` with a feasible
classical greedy minimum-expected-posterior-variance policy and a nonnegative
lower bound. It never labels an incomplete search optimal. The test parameters,
ability prior and conditional independence are caller assumptions; determining
item parameters, psychometric validity, ability stability or frequentist coverage
requires separate data and validation. The model is unidimensional and advisory.

The independent test enumerates full joint item-response worlds for 60 small
designs. The benchmark `research/program/results/psychometrics-t87.json` compares
the lookahead with greedy minimum expected posterior variance and maximum Fisher
information on 8, 12 and 16 synthetic items. See [Bayesian selection criteria
for adaptive testing](https://files.eric.ed.gov/fulltext/ED424235.pdf) for classical
criteria. The measured lower posterior variance is a model-based comparison,
not an observed improvement in real agent competence.

## Prospective adaptive mission qualification

POST `/v1/audit/pulse/missions` freezes a mission digest, a finite family of
trial cells (trial ID, arm, stratum), minimum probabilities per requirement,
joint target, risk budget and a declared cost budget. Each cell has a unit cost
and an optional planning weight. Verify-bound, non-solo trials are required by
default. A caller may explicitly accept declared outcomes. The server locks the
referenced trials in canonical order and refuses a newly frozen mission if any
referenced trial already has an attached session. GET `/v1/audit/pulse/missions/{id}`
recomputes current evidence and qualification, including revocations and TTL.

The risk for each cell is its prospective trial's confidence-sequence allocation.
The sum is computed as an exact rational and must fit the frozen mission risk.
For cell c, let G_t contain all prior registered choices and observed evidence.
At the next unit the chosen cell is G_t-measurable. Under the assumption that
the true binary success probability for that cell remains p_c conditional on
the global past and selected cell, its likelihood-ratio process updates only
when that cell is chosen. At other steps its multiplier is one. The conditional
martingale property and Ville's inequality therefore hold under this adaptive
allocation. Unknown labels enlarge bounds by taking both possible completions.
The union bound applies to the whole frozen family, for all looks and stopping
times, without requiring independence between cells. This guarantee does not
allocate a risk budget across separately commissioned missions.

With simultaneous marginal success intervals `[L_c,U_c]`, the probability of
all required future events succeeding lies between `max(0,sum L_c-(m-1))` and
`min U_c` by Fréchet bounds, for any dependence. This composition assumes that
the required events in the new mission have the same marginals as their trial
conditions. It does not infer a transportable ability or independence from the
observations. The mission advises `qualified` if all lower bounds meet their
requirements and the joint target. It advises `below_target` if an upper bound
is below a required threshold. If neither condition holds, it chooses another
affordable cell or stops as `inconclusive`. When registered unknown units can
still be resolved, `resolve_evidence` directs attention to those units. The
budget counts units included in the frozen horizons at caller-declared costs;
it is not a reservation or enforcement of actual execution spend.

The allocation engine proposes counts over remaining affordable cells. The
default next-cell choice uses weighted interval width per cost within that
plan. An optional `probe_model` supplies a discrete latent-ability prior and
cell-specific response probability tables. The policy can select a cell by
its model-based one-step posterior variance reduction, `Cov(theta,Y)^2 /
(p*(1-p))`, per unit cost. These model probabilities affect advice only and
never replace the confidence bounds. The adaptive choice must occur before
the next outcome and preserve the declared conditional cell law. Selecting
heterogeneous item difficulty within a cell can violate that law; a new
condition must occupy its own frozen cell. `can_execute=false` throughout.

Independent validation includes exact Fréchet checks over arbitrary joint
distributions and an exact first-exit probability DP under the actual adaptive
policy, including a deliberately misspecified probe model. The synthetic
benchmark `research/program/results/pulse-mission-t89.json` compares a fixed
sample plan, fixed-order anytime stopping, adaptive allocation and optional
psychometric selection on 100 shared draws per regime. In the weak scenario,
mean declared cost falls from 55.89 (fixed-order anytime) to 30.81 (adaptive)
and 29.43 (adaptive probe), with 84 correct negative decisions in all three.
The strong scenario has a small cost improvement; the borderline scenario
remains inconclusive under all policies. These simulations do not establish
performance or qualification of actual agents.
