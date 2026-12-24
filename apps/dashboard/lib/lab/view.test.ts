import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { at, put, readCatalogue, rows, sentence, show, span, stage } from "./view.ts";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8").replaceAll("\r\n", "\n");
const snapshot = readCatalogue(JSON.parse(read("./snapshot.json")));

test("the snapshot holds the measured files byte for byte", () => {
  for (const [name, { sha256, text }] of Object.entries(snapshot.results)) {
    assert.equal(createHash("sha256").update(text).digest("hex"), sha256);
    assert.equal(text, read(`../../../../research/next/results/${name}.json`));
  }
});

test("every finding and every figure can be drawn", () => {
  assert.ok(snapshot.pages.length >= 15);
  for (const p of snapshot.pages) {
    for (const f of p.findings) assert.doesNotMatch(sentence(f, snapshot.results), /[{}]|none|NaN/);
    for (const f of p.figures) {
      const drawn = rows(f, snapshot.results);
      assert.ok(drawn.length > 1 && drawn.every(r => r.cells.some(v => v !== null)), p.id + f.title);
    }
  }
});

test("hypotheses are never shown as results, and stages come from the measurements", () => {
  assert.ok(snapshot.hypotheses.length >= 8);
  for (const h of snapshot.hypotheses) assert.ok(h.test && h.why && h.sources.length && (!h.page || snapshot.pages.some(p => p.id === h.page)), h.id);
  const [page] = snapshot.pages, figure = page.figures[0];
  assert.match(stage({ ...page, figures: [{ ...figure, evidence: "synthetic" }] }).label, /not measured on real data/);
  assert.match(stage({ ...page, figures: [{ ...figure, evidence: "real" }] }).label, /^Prototype, measured/);
  assert.equal(stage({ ...page, engine: null }).label, "Study");
});

test("pointers read and change one place", () => {
  assert.equal(at({ "a/b": [1, { c: 2 }] }, "/a~1b/1/c"), 2);
  assert.equal(at({}, "/constructor"), undefined);
  const before = { x: [1, 2] };
  assert.deepEqual(put(before, "/x/1", 5), { x: [1, 5] });
  assert.deepEqual(before, { x: [1, 2] });
  assert.throws(() => put(before, "/y", 1));
});

test("unknown versions and unsafe pages are left out", () => {
  assert.throws(() => readCatalogue({ catalogue: 2 }));
  const [page] = snapshot.pages;
  const c = readCatalogue({ ...snapshot, pages: [page, { ...page, lab: 2 }, { ...page, id: "../x" }, { ...page, prior: [["x", "javascript:alert(1)"]] }] });
  assert.equal(c.pages.length, 1);
});

test("numbers are written for people", () => {
  assert.equal(show(0.0072, "pct"), "0.7%"); assert.equal(show(4248, "int"), "4,248");
  assert.equal(show(0.0000032, "num"), "0.0000032"); assert.equal(show(true, "yes"), "Yes"); assert.equal(show([], "list"), "none");
});

test("the axis of an interval chart holds every value and zero", () => {
  assert.deepEqual(span([0.2, 0.9]), [0, 1]); assert.deepEqual(span([0.01, 0.054, null]), [0, 0.1]);
  assert.deepEqual(span([-0.054, 0.358]), [-0.1, 0.4]); assert.deepEqual(span([-0.02, -0.01]), [-0.05, 0]); assert.deepEqual(span([]), [0, 1]);
});
