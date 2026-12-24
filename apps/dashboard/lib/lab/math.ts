/** Small MathML writer. The strings are constants of this repository, never user input. */
const i = (x: string) => `<mi>${x}</mi>`, n = (x: string | number) => `<mn>${x}</mn>`, o = (x: string) => `<mo>${x}</mo>`;
const r = (...x: string[]) => `<mrow>${x.join("")}</mrow>`;
const sub = (a: string, b: string) => `<msub>${a}${b}</msub>`, sup = (a: string, b: string) => `<msup>${a}${b}</msup>`;
const frac = (a: string, b: string) => `<mfrac>${a}${b}</mfrac>`;
const under = (a: string, b: string, c?: string) => c ? `<munderover>${a}${b}${c}</munderover>` : `<munder>${a}${b}</munder>`;
const text = (x: string) => `<mtext>${x}</mtext>`;
const par = (...x: string[]) => r(o("("), ...x, o(")"));
const P = (...x: string[]) => r(i("P"), par(...x));
const sum = (from: string, to?: string) => under(o("∑"), from, to);
const choose = (a: string, b: string) => r(o("("), `<mfrac linethickness="0">${a}${b}</mfrac>`, o(")"));

export type Equation = { mathml: string; say: string };

export const EQUATIONS: Record<string, Equation[]> = {
  effects: [{
    say: "For every reachable history h, the number of effects applied is at most one.",
    mathml: r(o("∀"), i("h"), o("∈"), text("reachable histories"), o(":"), text("effects"), par(i("h")), o("≤"), n(1)),
  }],
  calibrate: [{
    say: "The number of true successes K is kept when, for some split of judge errors, the labelled sample is not too unlikely.",
    mathml: r(i("C"), o("="), o("{"), i("K"), o(":"), under(i("max"), i("ν")), i("p"), par(i("K"), o(","), i("ν")), o(">"), i("α"), o("}"), o(","), text(" "), P(i("K"), o("∈"), i("C")), o("≥"), n(1), o("−"), i("α")),
  }],
  adaptive_gate: [{
    say: "The g-th test after j promotions runs at level alpha times the product of the weights of the past waits, times the weight of g.",
    mathml: r(sub(i("α"), i("g")), o("="), i("α"), under(o("∏"), r(i("i"), o("="), n(1)), i("j")), i("w"), par(sub(i("g"), i("i"))), i("w"), par(i("g")), o(","), text(" "), i("w"), par(i("g")), o("="), frac(n(1), r(i("g"), par(i("g"), o("+"), n(1))))),
  }, {
    say: "The probability of ever promoting a candidate that is not better is at most alpha.",
    mathml: r(P(text("some promoted candidate is not better")), o("≤"), i("α")),
  }],
  horizon: [{
    say: "With one success rate p per task, k successes in a row have probability E of p to the k, which is at least E of p, to the k.",
    mathml: r(i("E"), o("["), sup(i("p"), i("k")), o("]"), o("≥"), sup(r(i("E"), o("["), i("p"), o("]")), i("k"))),
  }, {
    say: "The bound is the minimum of E of p to the k over all laws F whose probability of j successes in m trials lies in its exact interval.",
    mathml: r(i("L"), o("="), under(i("min"), i("F")), i("E"), o("["), sup(i("p"), i("k")), o("]"), text(" with "), i("E"), o("["), choose(i("m"), i("j")), sup(i("p"), i("j")), sup(par(n(1), o("−"), i("p")), r(i("m"), o("−"), i("j"))), o("]"), o("∈"), o("["), sub(i("l"), i("j")), o(","), sub(i("u"), i("j")), o("]")),
  }],
  frontier: [{
    say: "Configuration i passes when the probability of seeing so few losses, if the loss rate were at the limit, is at most delta. The walk stops at the first failure.",
    mathml: r(sub(i("p"), i("i")), o("="), sum(r(i("x"), o("="), n(0)), sub(i("L"), i("i"))), choose(i("n"), i("x")), sup(i("ℓ"), i("x")), sup(par(n(1), o("−"), i("ℓ")), r(i("n"), o("−"), i("x"))), o("≤"), i("δ")),
  }],
  blame: [{
    say: "Step s is a crossing when keeping s minus one steps still succeeds mostly and keeping s steps fails mostly.",
    mathml: r(i("p"), par(i("s"), o("−"), n(1)), o(">"), i("c"), o(">"), i("p"), par(i("s"))),
  }, {
    say: "A side is settled when its evidence reaches T plus one, over delta.",
    mathml: r(sub(i("e"), i("t")), o("≥"), frac(r(i("T"), o("+"), n(1)), i("δ"))),
  }],
  labels: [{
    say: "The label of an output is the union of the labels of everything that was read to produce it.",
    mathml: r(text("label"), par(i("y")), o("="), under(o("⋃"), r(i("x"), o("∈"), text("reads"), par(i("y")))), text("label"), par(i("x"))),
  }],
  shared_failures: [{
    say: "k agents whose failures have mean correlation phi count as k over one plus k minus one times phi agents.",
    mathml: r(sub(i("k"), text("eff")), o("="), frac(i("k"), r(n(1), o("+"), par(i("k"), o("−"), n(1)), i("φ")))),
  }],
  portfolio: [{
    say: "The next agent is the one with the largest expected number of newly solved tasks per unit of cost.",
    mathml: r(sub(i("a"), text("next")), o("="), under(text("arg max"), i("a")), frac(n(1), sub(i("c"), i("a"))), sum(i("t")), sub(i("U"), i("t")), sub(i("p"), r(i("a"), o(","), i("t")))),
  }, {
    say: "After its attempt, each task stays unsolved with the probability that this agent fails.",
    mathml: r(sub(i("U"), i("t")), o("←"), sub(i("U"), i("t")), par(n(1), o("−"), sub(i("p"), r(i("a"), o(","), i("t"))))),
  }],
  locate: [{
    say: "The probability that the true set of stale memories S star ever falls below alpha times the weighted mean likelihood is at most alpha.",
    mathml: r(P(text("some "), i("t"), o(":"), text(" "), sub(i("L"), i("t")), par(sup(i("S"), o("*"))), o("<"), i("α"), sum(i("T")), i("w"), par(i("T")), sub(i("L"), i("t")), par(i("T"))), o("≤"), i("α")),
  }, {
    say: "Final check: the expected change of the evidence is one when a memory called fresh is stale, so it confirms wrongly with probability at most alpha.",
    mathml: r(i("d"), frac(i("b"), i("d")), o("+"), par(n(1), o("−"), i("d")), frac(r(n(1), o("−"), i("b")), r(n(1), o("−"), i("d"))), o("="), n(1)),
  }],
  equilibrium: [{
    say: "The share q of right memories moves towards v plus one minus v times f of q, where v is the share checked and f the success of the agent.",
    mathml: r(i("q"), o("←"), i("v"), o("+"), par(n(1), o("−"), i("v")), i("f"), par(i("q"))),
  }, {
    say: "Lineage: an answer copied from another is right only if its line of copies goes back to a checked one, with h the chance that a copy keeps the meaning.",
    mathml: r(i("q"), o("="), frac(i("v"), r(n(1), o("−"), par(n(1), o("−"), i("v")), i("h")))),
  }],
  preflight: [{
    say: "A skill is shown when the exact lower bound of its success, after k successes in n questions, reaches the level needed.",
    mathml: r(sub(i("p"), text("low")), par(i("k"), o(","), i("n")), o("≥"), sub(i("p"), text("needed")), o(","), text(" "), P(i("X"), o("≥"), i("k"), text(" | "), i("n"), o(","), sub(i("p"), text("low"))), o("="), n("5%")),
  }, {
    say: "An arm with k invalid answers in n is stopped when so many would be unlikely at the rate allowed, lambda.",
    mathml: r(P(i("X"), o("≥"), i("k"), text(" | "), i("n"), o(","), i("λ")), o("≤"), n("5%")),
  }],
  memory_upkeep: [{
    say: "An answer is checked, then stored, when the share m of the votes for it is at most theta. Theta falls after each check and rises otherwise, so that the share checked follows the budget b.",
    mathml: r(text("check if "), sub(i("m"), i("t")), o("≤"), sub(i("θ"), i("t")), o(","), text(" "), sub(i("θ"), r(i("t"), o("+"), n(1))), o("="), sub(i("θ"), i("t")), o("−"), n("0.02"), text(" if checked, "), o("+"), n("0.02"), i("b"), text(" if not")),
  }],
  whole_chain: [{
    say: "Effect of a piece: over the 8 settings s of the three other pieces, the mean success with it minus the mean success without it.",
    mathml: r(sub(i("E"), i("j")), o("="), frac(n(1), n(8)), sum(i("s")), par(sub(i("y"), r(i("s"), o(","), text("with "), i("j"))), o("−"), sub(i("y"), r(i("s"), o(","), text("without "), i("j"))))),
  }],
  frontier_calls: [{
    say: "Tokens read again: at each call, at most what the call before had read and written.",
    mathml: r(text("again"), o("="), frac(r(sum(i("t")), text("min"), par(sub(i("in"), i("t")), o(","), sub(i("in"), r(i("t"), o("−"), n(1))), o("+"), sub(i("out"), r(i("t"), o("−"), n(1))))), r(sum(i("t")), sub(i("in"), i("t"))))),
  }],
};
