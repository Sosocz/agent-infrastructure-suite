import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { binomialAtMost, Crossing, exactInterval, explore, frontier, Gate, horizon, selectionWorld, type Strategy } from "./engines.ts";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8").replaceAll("\r\n", "\n");
const cases = JSON.parse(read("./engine-cases.test.json"));
const near = (a: number, b: number, within = 1e-9) => assert.ok(Math.abs(a - b) <= within, `${a} is not ${b}`);

test("the portal shows the measured files byte for byte", () => {
  const { files } = JSON.parse(read("./results.json"));
  assert.ok(Object.keys(files).length >= 9);
  for (const [name, { sha256, text }] of Object.entries<{ sha256: string; text: string }>(files)) {
    assert.equal(createHash("sha256").update(text).digest("hex"), sha256);
    assert.equal(text, read(`../../../../research/next/results/${name}.json`));
  }
});

test("horizon gives the bounds of the Python engine", () => {
  for (const [counts, k, alpha, want] of cases.horizon) {
    const got = horizon(counts, k, alpha);
    near(got.lower, want.lower, 1e-5); near(got.upper, want.upper, 1e-5); near(got.guess, want.independent_guess);
  }
  assert.throws(() => horizon([1], 3, 0.05));
});

test("frontier gives the choice and the p-values of the Python engine", () => {
  for (const [losses, limit, delta, chosen, p] of cases.frontier) {
    const got = frontier(losses.map((row: number[]) => row.reduce((a, b) => a + b, 0)), losses[0].length, limit, delta);
    assert.equal(got.chosen, chosen);
    assert.equal(got.tested.length, p.length);
    got.tested.forEach((x, i) => near(x, p[i]));
  }
});

test("gate takes the same promotions", () => {
  for (const [first, stream, limit, want, level] of cases.gate) {
    const gate = new Gate(Uint8Array.from(first), 0.05, limit);
    assert.deepEqual(stream.map((c: number[]) => gate.submit(Uint8Array.from(c))), want);
    near(gate.level(), level, 1e-15);
  }
});

test("effects reaches the same states and the same shortest duplicate", () => {
  for (const [name, stale, states, most, history, unknown] of cases.effects)
    assert.deepEqual(explore(name as Strategy, stale), { states, maxEffects: most, unknown, history });
});

test("crossing asks for the same replays and names the same step", () => {
  for (const [steps, delta, replays, step] of cases.crossing) {
    const search = new Crossing(steps, delta);
    for (const [t, success] of replays) {
      assert.equal(search.state().replayFrom, t);
      search.add(t, success);
    }
    assert.deepEqual(search.state(), { step, replayFrom: null });
  }
});

test("exact interval and simulation are reproducible", () => {
  const [low, high] = exactInterval(3, 20, 0.025);
  near(1 - binomialAtMost(2, 20, low), 0.025); near(binomialAtMost(3, 20, high), 0.025);
  assert.deepEqual(selectionWorld(7, 100, 30, 0.6, 0, 0), selectionWorld(7, 100, 30, 0.6, 0, 0));
});
