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

export const EQUATIONS = {
  effects: [{
    say: "For every reachable history h, the number of effects applied is at most one.",
    mathml: r(o("∀"), i("h"), o("∈"), text("reachable histories"), o(":"), text("effects"), par(i("h")), o("≤"), n(1)),
  }],
  judge: [{
    say: "The number of true successes K is kept when, for some split of judge errors, the labelled sample is not too unlikely.",
    mathml: r(i("C"), o("="), o("{"), i("K"), o(":"), under(i("max"), i("ν")), i("p"), par(i("K"), o(","), i("ν")), o(">"), i("α"), o("}"), o(","), text(" "), P(i("K"), o("∈"), i("C")), o("≥"), n(1), o("−"), i("α")),
  }],
  selection: [{
    say: "The g-th test after j promotions runs at level alpha times the product of the weights of the past waits, times the weight of g.",
    mathml: r(sub(i("α"), i("g")), o("="), i("α"), under(o("∏"), r(i("i"), o("="), n(1)), i("j")), i("w"), par(sub(i("g"), i("i"))), i("w"), par(i("g")), o(","), text(" "), i("w"), par(i("g")), o("="), frac(n(1), r(i("g"), par(i("g"), o("+"), n(1))))),
  }, {
    say: "The probability of ever promoting a candidate that is not better is at most alpha.",
    mathml: r(P(text("some promoted candidate is not better")), o("≤"), i("α")),
  }],
  reliability: [{
    say: "With one success rate p per task, k successes in a row have probability E of p to the k, which is at least E of p, to the k.",
    mathml: r(i("E"), o("["), sup(i("p"), i("k")), o("]"), o("≥"), sup(r(i("E"), o("["), i("p"), o("]")), i("k"))),
  }, {
    say: "The bound is the minimum of E of p to the k over all laws F whose probability of j successes in m trials lies in its exact interval.",
    mathml: r(i("L"), o("="), under(i("min"), i("F")), i("E"), o("["), sup(i("p"), i("k")), o("]"), text(" with "), i("E"), o("["), choose(i("m"), i("j")), sup(i("p"), i("j")), sup(par(n(1), o("−"), i("p")), r(i("m"), o("−"), i("j"))), o("]"), o("∈"), o("["), sub(i("l"), i("j")), o(","), sub(i("u"), i("j")), o("]")),
  }],
  budget: [{
    say: "Configuration i passes when the probability of seeing so few losses, if the loss rate were at the limit, is at most delta. The walk stops at the first failure.",
    mathml: r(sub(i("p"), i("i")), o("="), sum(r(i("x"), o("="), n(0)), sub(i("L"), i("i"))), choose(i("n"), i("x")), sup(i("ℓ"), i("x")), sup(par(n(1), o("−"), i("ℓ")), r(i("n"), o("−"), i("x"))), o("≤"), i("δ")),
  }],
  diagnosis: [{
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
  fleet: [{
    say: "k agents whose failures have mean correlation phi count as k over one plus k minus one times phi agents.",
    mathml: r(sub(i("k"), text("eff")), o("="), frac(i("k"), r(n(1), o("+"), par(i("k"), o("−"), n(1)), i("φ")))),
  }],
  propagation: [{
    say: "A conclusion keeps its support as long as one of its justifications has all its premises supported.",
    mathml: r(text("ok"), par(i("c")), o("="), under(o("⋁"), r(i("J"), o("∈"), text("justifications"), par(i("c")))), under(o("⋀"), r(i("x"), o("∈"), i("J"))), text("ok"), par(i("x"))),
  }],
} satisfies Record<string, Equation[]>;
