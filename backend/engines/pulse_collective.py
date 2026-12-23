"""Collective Pulse: estimate each agent's reliability from agreements alone (Dawid-Skene, 1979).

When several agents answer the same items and no answer is verified, the pattern of agreements
still says something about each agent. Dawid and Skene model each agent by a confusion matrix
and each item by an unknown true class, and fit both by expectation-maximization.

Assumptions, returned with every result, and their consequences:
- agents err independently given the true class. Correlated agents (same model, same prompt,
  copied answers) look reliable together: the estimate is then biased upwards. A triplet check
  reports deviations from the symmetric-noise model. It is a heuristic, not a test of
  conditional independence: asymmetric but independent errors also trigger it (counter-example
  by Codex2, in the tests), and it never attributes a copy;
- a majority of the weight is right: EM starts from the majority vote, so a field of agents that
  are mostly wrong in the same way is read as right (label switching is not identifiable);
- the estimate is a point estimate without a confidence guarantee.

So the output is advice for where to spend verification, never evidence: it never counts as a
verified outcome in Pulse, never switches a model and never grants an execution right.
"""

from math import log

ITERATIONS = 200
SMOOTHING = 1.0  # Laplace pseudo-count per confusion cell


def _normalize(row):
    total = sum(row)
    return [x / total for x in row]


def estimate(answers, classes, iterations=ITERATIONS):
    """answers: {item: {agent: class}}. Returns reliabilities, item posteriors and warnings."""
    k = len(classes)
    if k < 2 or len(set(classes)) != k:
        raise ValueError("need_two_distinct_classes")
    if iterations < 1:
        raise ValueError("need_one_iteration")
    index = {c: i for i, c in enumerate(classes)}
    agents = sorted({a for votes in answers.values() for a in votes})
    items = sorted(answers)
    if not items or len(agents) < 2:
        raise ValueError("need_two_agents_and_one_item")
    for votes in answers.values():
        if any(v not in index for v in votes.values()):
            raise ValueError("unknown_class")
    # Initialization: soft majority vote.
    post = {}
    for it in items:
        counts = [0.0] * k
        for v in answers[it].values():
            counts[index[v]] += 1
        post[it] = _normalize([c + 1e-9 for c in counts])
    prior = [1 / k] * k
    conf = {}
    previous = None
    for step in range(iterations):
        # M step: class prior and confusion matrices, with Laplace smoothing.
        prior = _normalize([sum(post[it][j] for it in items) + SMOOTHING for j in range(k)])
        conf = {}
        for a in agents:
            m = [[SMOOTHING] * k for _ in range(k)]
            for it in items:
                v = answers[it].get(a)
                if v is not None:
                    for j in range(k):
                        m[j][index[v]] += post[it][j]
            conf[a] = [_normalize(r) for r in m]
        # E step: posterior of each item's true class.
        loglik = 0.0
        for it in items:
            logs = [log(prior[j]) for j in range(k)]
            for a, v in answers[it].items():
                for j in range(k):
                    logs[j] += log(conf[a][j][index[v]])
            top = max(logs)
            weights = [2.718281828459045 ** (x - top) for x in logs]
            total = sum(weights)
            post[it] = [w / total for w in weights]
            loglik += top + log(total)
        if previous is not None and abs(loglik - previous) < 1e-9:
            break
        previous = loglik
    reliability = {
        a: sum(prior[j] * conf[a][j][j] for j in range(k)) for a in agents
    }  # probability of answering the true class, under the fitted model
    return {
        "reliability": reliability,
        "confusion": conf,
        "class_prior": dict(zip(classes, prior, strict=True)),
        "items": {it: classes[max(range(k), key=lambda j: post[it][j])] for it in items},
        "posterior": {it: dict(zip(classes, post[it], strict=True)) for it in items},
        "iterations": step + 1,
        "dependence_warning": triplet_consistency(answers, agents, k),
        "assumptions": [
            "errors_conditionally_independent_given_true_class",
            "majority_of_weight_right_label_switching_not_identifiable",
            "point_estimate_without_confidence_guarantee",
        ],
        "counts_as_verified": False,
        "can_execute": False,
    }


def _agreement(answers, a, b, k):
    """s = (k P(a = b) - 1) / (k - 1). Under independent symmetric noise, s = q_a q_b with
    q = (k p - 1) / (k - 1) and p the accuracy. None when fewer than 10 shared items."""
    both = [v for v in answers.values() if a in v and b in v]
    if len(both) < 10:
        return None
    same = sum(v[a] == v[b] for v in both) / len(both)
    return (k * same - 1) / (k - 1)


def triplet_consistency(answers, agents, k, min_signal=0.05, spread=0.3):
    """Deviation from the symmetric-noise model, by the method of triplets. A heuristic.

    Under conditionally independent, class-symmetric errors and comparable shared items, for each
    agent a and each pair (b, c) of other agents, q_a squared = s_ab s_ac / s_bc, so every pair
    gives the same value up to noise. Asymmetric confusion breaks that rank-one structure
    without any dependence: a flag is then a false alarm, and its rate is not controlled. A copy of a breaks it: the
    triplet with the copy says a is perfect, the others do not. The fitted Dawid-Skene model
    cannot see this, because it fits copies as near-perfect agents and then predicts their
    agreement: checking agreement against the fitted model was tried and missed every copy.
    Flags an agent when its estimates spread by more than `spread`. A dependent pair makes every
    triplet that contains it inconsistent, so the flag tells that independence fails and which
    agents see it, not who copied whom: honest agents may be flagged too (measured, see tests).
    """
    s = {}
    for x in range(len(agents)):
        for y in range(x + 1, len(agents)):
            value = _agreement(answers, agents[x], agents[y], k)
            s[agents[x], agents[y]] = s[agents[y], agents[x]] = value
    report = {}
    for a in agents:
        others = [b for b in agents if b != a]
        values = []
        for i in range(len(others)):
            for j in range(i + 1, len(others)):
                b, c = others[i], others[j]
                ab, ac, bc = s.get((a, b)), s.get((a, c)), s.get((b, c))
                if None in (ab, ac, bc) or bc < min_signal:
                    continue
                values.append(min(1.0, max(0.0, ab * ac / bc)))
        if len(values) >= 2:
            report[a] = {
                "q_squared_min": min(values),
                "q_squared_max": max(values),
                "flagged": max(values) - min(values) > spread,
            }
    return report
