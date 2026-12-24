import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { explore, Gate, selectionWorld, type Strategy } from "./engines.ts";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8").replaceAll("\r\n", "\n");
const cases = JSON.parse(read("./engine-cases.test.json"));
const near = (a: number, b: number, within = 1e-9) => assert.ok(Math.abs(a - b) <= within, `${a} is not ${b}`);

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

test("simulation is reproducible", () => {
  assert.deepEqual(selectionWorld(7, 100, 30, 0.6, 0, 0), selectionWorld(7, 100, 30, 0.6, 0, 0));
});
