import assert from "node:assert/strict";
import { test } from "node:test";

import { EMPTY, fraction, money, percent } from "./format.ts";

test("exact fraction: EUR 34.20 over 90 obligations, truncated to the micro-unit", () => {
  assert.deepEqual(fraction({ num: "34200000", den: "90" }), { text: "0.38", exact: true });
  assert.deepEqual(fraction({ num: "10", den: "3" }), { text: "0.000003", exact: false });
  assert.deepEqual(fraction(null), { text: EMPTY, exact: true });
  assert.deepEqual(fraction({ num: "1", den: "0" }), { text: EMPTY, exact: true });
  assert.deepEqual(fraction({ num: "x", den: "1" }), { text: EMPTY, exact: true });
});


test("money keeps exact micro-units", () => {
  assert.equal(money(34200000), "34.20");
  assert.equal(money(12500), "0.0125");
  assert.equal(money(1), "0.000001");
  assert.equal(money(0), "0.00");
  assert.equal(money(1234567890000), "1,234,567.89");
  assert.equal(money(null), EMPTY);
  assert.equal(money(1.5), EMPTY);
});

test("percent never shows a failure as 100%", () => {
  assert.equal(percent(0.948), "94.8%");
  assert.equal(percent(0.9), "90%");
  assert.equal(percent(0.999999999), "99.99%");
  assert.equal(percent(1), "100%");
  assert.equal(percent(1 / 3), "33.33%");
  assert.equal(percent(0.6), "60%");
  assert.equal(percent(undefined), EMPTY);
});
