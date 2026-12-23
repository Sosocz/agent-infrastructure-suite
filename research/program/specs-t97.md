# Formal specifications, T92 to T97

Each section gives the state, the property, its assumptions and the check. The proofs are short and
elementary. Tests named here are the evidence, not a machine-checked proof.

## Web of conclusions

Facts F map to (state, version). A rule r of claim c has support groups G1..Gk and exclusions E. Each
premise evaluates to yes, no or unknown.

- status(r) = contradicted if some exclusion is yes, or every group contains a no.
- status(r) = supported if every exclusion is no and some group is all yes.
- status(r) = recheck otherwise.

The claim graph is acyclic: publication refuses a cycle. Let S(F) be the statuses given by evaluating
every rule once in topological order.

**Property.** After `refresh`, stored statuses equal S(F) for the facts read under lock.
**Argument.** A status changes only if a premise changes. The refresh visits, in topological order,
every rule with a changed premise, and stops where the status is unchanged. By induction on the order,
an unvisited rule has unchanged inputs.
**Read contract.** `current` is true only if no source event is pending and no fact has expired, both
evaluated under the same shared lock as the status.
**Check.** 70-step random histories against full recomputation, concurrent publishers, and a
deterministic interleaving test for mixed reads (`tests/api/test_conclusion_web_api.py`).

## Graded autonomy

Level j requires failure rate p <= theta_j. For audited outcomes x_t, and q < theta, the process
M_t = product of (q/theta)^x ((1-q)/(1-theta))^(1-x) is a non-negative supermartingale whenever the
conditional failure rate is at least theta.

**Property.** With mixtures over q and the threshold set by `risk_ppm`, the probability of ever holding
an undeserved level is at most `risk_ppm` (Ville), at any stopping time.
**Demotion.** An e-detector with threshold `alarm_run` keeps the mean run between false alarms at least
`alarm_run`.
**Assumptions.** The observer sees failures, the audit draw is unknown to the agent, and the conditional
rate stays above theta for the whole period in question. Silence past the deadline counts as a failure.
**Check.** `tests/independent/test_autonomy.py`, then the simulation `autonomy_t93.py`.

## Federation

An issuer log is e_1..e_n with prev(e_i) = H(e_(i-1)) and one signature per entry under the key in force
at i. A rotation is signed by the old key and proves possession of the new one.

**Integrity.** Changing an accepted entry needs a hash collision or a forged signature.
**Fork evidence.** Two valid entries with the same issuer and position and different hashes prove
equivocation. Any node can check the pair alone. The verdict is permanent.
**Bounded staleness.** A statement is usable at t only if t - head_at <= max_silence, so an isolated node
stops using it after max_silence plus the clock skew between issuer and node.
**Not covered.** An issuer that lies consistently, and partitions that never exchange logs.
**Check.** `tests/independent/test_federation.py`, `tests/api/test_federation_api.py`, `federation_t94.py`.

## Private statistics

A release adds discrete Gaussian noise with sigma^2 = Delta^2 / (2 rho) to each integer.

**Property.** Each release is rho-zCDP for one unit. Losses add up, and the ledger refuses a release that
would exceed the budget, in one locked transaction. A replay returns stored values and costs nothing.
**Conversion.** epsilon = rho + 2 sqrt(rho ln(1/delta)) (Bun and Steinke, proposition 3).
**Assumptions.** Delta is right, the unit is right, and the host is trusted.
**Check.** `tests/independent/test_privacy.py`, `tests/api/test_privacy_api.py`, `privacy_t97.py`.

## Context packing and replicas

`pack` never exceeds the byte budget, keeps every required passage or refuses, and returns the digest of
each kept passage. No relevance guarantee is given.

`fetch(d, R)` returns b only if SHA-256(b) = d. It returns a valid copy if at least one replica answers
correctly before the deadline. It says nothing about freshness: that comes from the signed digest.

## Architecture decisions

- One PostgreSQL database per installation. Federation copies signed logs and needs no consensus.
- AIS never holds issuer private keys.
- Human decisions (trust, approval, policy, budget) are absent from MCP.
- Embeddings stay optional: BM25 needs no model, and callers can supply better scores.
- Replica selection runs in the client: the server never fetches caller-supplied addresses.
- No dependency was added.

## Secure sum (T98)

n participants, threshold t, at most c colluders, 2t > n + c. Protocol and threat model:
`backend/engines/secure_sum.py`.

**Property.** The host and any c participants learn only the sum of the others, with noise that makes it
rho-zCDP (computational). A participant that leaves at any step does not block a round with t left.
**Not covered.** False inputs, a host that stops a round or publishes a false total. No external review.
**Budget.** Reserved when the round opens, returned only if it ends before `unmask` opens.
**Check.** `tests/independent/test_secure_sum.py`, `tests/api/test_secure_sum_api.py`.

## Fair attention queue (T98)

**Property.** Waiting time is at most D = N I/B + G whatever the load of the other priorities. Statement
and proof: `research/program/attention_t98.py`. **Check.** `tests/api/test_attention.py`.
