/** Browser versions of the experimental engines in `research/next/bricks`. Same algorithms, same limits.
 *  `engines.test.ts` replays answers of the Python engines. The proofs and the full texts stay with the Python files. */

export function comb(n: number, k: number): number {
  let out = 1;
  for (let i = 1; i <= Math.min(k, n - k); i++) out = out * (n - i + 1) / i;
  return k < 0 || k > n ? 0 : out;
}

const LOG_FACTORIAL = [0];
function logComb(n: number, k: number): number {
  for (let i = LOG_FACTORIAL.length; i <= n; i++) LOG_FACTORIAL.push(LOG_FACTORIAL[i - 1]! + Math.log(i));
  return LOG_FACTORIAL[n]! - LOG_FACTORIAL[k]! - LOG_FACTORIAL[n - k]!;
}

/** P(Binomial(n, p) <= k). */
export function binomialAtMost(k: number, n: number, p: number): number {
  if (k < 0) return 0;
  if (k >= n || p <= 0) return 1;
  if (p >= 1) return 0;
  let out = 0;
  for (let i = 0; i <= k; i++) out += Math.exp(logComb(n, i) + i * Math.log(p) + (n - i) * Math.log1p(-p));
  return Math.min(1, out);
}

/** Exact interval of Clopper and Pearson, each side at `risk`. */
export function exactInterval(x: number, n: number, risk: number): [number, number] {
  const cut = (wide: number, narrow: number, tooFar: (p: number) => boolean) => {
    for (let i = 0; i < 50; i++) {
      const mid = (wide + narrow) / 2;
      if (tooFar(mid)) wide = mid; else narrow = mid;
    }
    return wide;
  };
  return [
    x > 0 ? cut(0, x / n, p => 1 - binomialAtMost(x - 1, n, p) <= risk) : 0,
    x < n ? cut(1, x / n, p => binomialAtMost(x, n, p) <= risk) : 1,
  ];
}

/* ── Horizon ──────────────────────────────────────────────────────────────── */

const GRID = 201;

function simplex(cost: number[], rows: number[][], right: number[]): number[] {
  const m = rows.length, n = cost.length;
  const table = rows.map((r, i) => [...r, ...Array.from({ length: m }, (_, j) => Number(i === j)), right[i]!]);
  const basis = rows.map((_, i) => n + i);
  const pivot = (i: number, j: number) => {
    const by = table[i]![j]!;
    const head = table[i] = table[i]!.map(x => x / by);
    table.forEach((row, r) => {
      const f = row[j]!;
      if (r !== i && f) table[r] = row.map((x, c) => x - f * head[c]!);
    });
    basis[i] = j;
    return head;
  };
  let line: number[] = [];
  for (const phase of [1, 2]) {
    const c = phase === 1 ? [...Array(n).fill(0), ...Array(m).fill(1), 0] : [...cost, ...Array(m).fill(0), 0];
    line = c.map((x, j) => x - table.reduce((s, row, i) => s + c[basis[i]!]! * row[j]!, 0));
    for (let step = 0; step < 5000; step++) {
      let j = -1;
      for (let k = 0; k < n; k++) {
        if (line[k]! < -1e-10 && (j < 0 || (step <= 200 && line[k]! < line[j]!))) j = k;
      }
      if (j < 0) break;
      let i = -1, best = Infinity;
      table.forEach((row, r) => {
        if (row[j]! <= 1e-9) return;
        const ratio = row[row.length - 1]! / row[j]!;
        if (ratio < best || (ratio === best && basis[r]! < basis[i]!)) { best = ratio; i = r; }
      });
      if (i < 0) throw new Error("unbounded");
      const head = pivot(i, j), f = line[j]!;
      line = line.map((x, k) => x - f * head[k]!);
    }
    if (phase === 1) {
      if (-line[line.length - 1]! > 1e-7) throw new Error("no_law_fits_the_intervals");
      for (let i = 0; i < m; i++) {
        if (basis[i]! < n) continue;
        let j = 0;
        for (let k = 1; k < n; k++) if (Math.abs(table[i]![k]!) > Math.abs(table[i]![j]!)) j = k;
        if (Math.abs(table[i]![j]!) > 1e-7) pivot(i, j); else table[i]!.fill(0, 0, n);
      }
    }
  }
  return line.slice(n, n + m).map(x => -x);
}

/** Lower bound of the minimum on [0, 1], from values and a bound on the second derivative over [a, b]. */
function enclosedMinimum(value: (p: number) => number, curvature: (b: number) => number): number {
  type Cell = [bound: number, a: number, b: number, fa: number, fb: number];
  const cell = (a: number, b: number, fa: number, fb: number): Cell =>
    [Math.min(fa, fb) - curvature(b) * (b - a) ** 2 / 8, a, b, fa, fb];
  const known = Array.from({ length: 65 }, (_, i) => value(i / 64));
  let best = Math.min(...known), settled = Infinity;
  const open: Cell[] = known.slice(1).map((f, i) => cell(i / 64, (i + 1) / 64, known[i]!, f));
  for (let budget = 100_000; open.length; budget--) {
    const c = open.pop()!;
    if (best - c[0] <= 1e-6 || budget <= 0) { settled = Math.min(settled, c[0]); continue; }
    const mid = (c[1] + c[2]) / 2, f = value(mid);
    best = Math.min(best, f);
    open.push(cell(c[1], mid, c[3], f), cell(mid, c[2], f, c[4]));
  }
  return settled;
}

function lowest(low: number[], high: number[], k: number, sign: 1 | -1): number {
  const m = low.length - 1, size = 2 * (m + 1), slip = m * m / (2 * (GRID - 1) ** 2);
  const grid = Array.from({ length: GRID }, (_, i) => i / (GRID - 1));
  const weight = (j: number, p: number) => comb(m, j) * p ** j * (1 - p) ** (m - j);
  const rows: number[][] = [], right: number[] = [];
  for (let j = 0; j <= m; j++) {
    const w = grid.map(p => weight(j, p));
    for (const [bound, slack] of [[high[j]! + slip, 1], [Math.max(0, low[j]! - slip), -1]] as const) {
      const at = rows.length;
      rows.push([...w, ...Array.from({ length: size }, (_, i) => i === at ? slack : 0)]);
      right.push(bound);
    }
  }
  rows.push([...grid.map(() => 1), ...Array(size).fill(0)]);
  right.push(1);
  const y = simplex([...grid.map(p => sign * p ** k), ...Array(size).fill(0)], rows, right);
  const up = low.map((_, j) => Math.max(0, -y[2 * j]!)), down = low.map((_, j) => Math.max(0, y[2 * j + 1]!));
  const c = down.map((d, j) => d - up[j]!);
  let bend = 0;
  for (let j = 0; j + 2 <= m; j++) bend = Math.max(bend, Math.abs(c[j + 2]! - 2 * c[j + 1]! + c[j]!));
  bend *= m * (m - 1);
  const shift = enclosedMinimum(
    p => sign * p ** k - c.reduce((s, x, j) => s + x * weight(j, p), 0),
    b => k * (k - 1) * b ** Math.max(k - 2, 0) + bend,
  );
  return shift + down.reduce((s, d, j) => s + d * low[j]! - up[j]! * high[j]!, 0);
}

export type Horizon = { lower: number; upper: number; guess: number };

/** `counts[j]`: tasks with j successes. Bounds on the share of tasks solved k times in a row. */
export function horizon(counts: number[], k: number, alpha: number): Horizon {
  const m = counts.length - 1, n = counts.reduce((a, b) => a + b, 0);
  if (m < 1 || m > 8 || n < 1 || Math.min(...counts) < 0 || k < 1 || k > 1000) throw new Error("invalid_request");
  const bounds = counts.map(x => alpha ? exactInterval(x, n, alpha / (2 * (m + 1))) : [x / n, x / n] as const);
  const low = bounds.map(b => b[0]), high = bounds.map(b => b[1]);
  return {
    lower: Math.max(0, lowest(low, high, k, 1)),
    upper: Math.min(1, -lowest(low, high, k, -1)),
    guess: (counts.reduce((s, x, j) => s + x * j, 0) / (n * m)) ** k,
  };
}

/* ── Frontier ─────────────────────────────────────────────────────────────── */

/** `losses[i]`: number of losses of configuration i on the same `units`, listed from the safest to the cheapest. */
export function frontier(losses: number[], units: number, limit: number, delta: number) {
  const tested: number[] = [];
  let chosen: number | null = null;
  for (const [i, x] of losses.entries()) {
    const p = binomialAtMost(x, units, limit);
    tested.push(p);
    if (p > delta) break;
    chosen = i;
  }
  return { chosen, tested };
}

/* ── Adaptive Gate ────────────────────────────────────────────────────────── */

export function signP(wins: number, losses: number): number {
  return losses < 0 ? 1 : binomialAtMost(losses, wins + losses, 0.5);
}

export class Gate {
  incumbent: Uint8Array;
  promotions = 0;
  private gap = 0;
  private share: number;
  private horizon: number | null;
  constructor(incumbent: Uint8Array, alpha: number, horizon: number | null = null) {
    this.incumbent = incumbent; this.share = alpha; this.horizon = horizon;
  }
  level(): number {
    const g = this.gap + 1;
    return this.share * (this.horizon ? (g <= this.horizon ? 1 / this.horizon : 0) : 1 / (g * (g + 1)));
  }
  submit(candidate: Uint8Array): boolean {
    const level = this.level(), [wins, losses] = compare(candidate, this.incumbent);
    this.gap++;
    if (signP(wins, losses) > level) return false;
    this.incumbent = candidate; this.share = level; this.gap = 0; this.promotions++;
    return true;
  }
}

export function compare(a: Uint8Array, b: Uint8Array): [wins: number, losses: number] {
  let wins = 0, losses = 0;
  for (let i = 0; i < a.length; i++) { if (a[i]! > b[i]!) wins++; else if (a[i]! < b[i]!) losses++; }
  return [wins, losses];
}

/* ── Effects ──────────────────────────────────────────────────────────────── */

export const STRATEGIES = ["replay", "record_unknown", "key", "key_forever", "lookup", "expiring", "versioned"] as const;
export type Strategy = typeof STRATEGIES[number];
export type EffectState = {
  pc: "start" | "send" | "wait" | "ack" | "done" | "unknown"; ledger: "empty" | "intent" | "done" | "unknown";
  flight: number[]; applied: number; born: number; known: boolean; open: boolean; left: number; version: number; expected: number;
};
const CAP = 3, OTHERS = 1;

export const effectStart = (attempts = 3): EffectState => ({
  pc: "start", ledger: "empty", flight: [], applied: 0, born: 0, known: false, open: false, left: attempts, version: 0, expected: 0,
});

/** Everything that can happen next, for the worker, the network, the destination and the other writer. */
export function effectMoves(s: EffectState, strategy: Strategy, stale = false): [string, EffectState][] {
  const out: [string, EffectState][] = [];
  const add = (name: string, change: Partial<EffectState>) => out.push([name, { ...s, ...change }]);
  const keyed = strategy === "key" || strategy === "key_forever", versioned = strategy === "versioned";
  for (const sent of [...new Set(s.flight)].sort((a, b) => a - b)) {
    const flight = [...s.flight];
    flight.splice(flight.indexOf(sent), 1);
    add("request dropped", { flight });
    const refused = (keyed && s.known) || (versioned && sent !== s.version);
    const after: Partial<EffectState> = { flight, known: true };
    if (!refused) Object.assign(after, {
      applied: Math.min(CAP, s.applied + 1), version: s.version + Number(versioned), born: s.born || s.version + 1,
    });
    const verb = refused ? "request refused" : "request applied";
    add(verb + ", response lost", after);
    if (s.pc === "wait") add(verb + ", response received", { ...after, pc: refused && versioned ? "start" : "ack" });
  }
  if (versioned && s.version < OTHERS + Number(s.applied > 0)) add("another writer moves the version", { version: s.version + 1 });
  if (strategy === "key" && s.known && !s.flight.length) add("key retention ends", { known: false });
  if (strategy === "expiring" && s.open) add("deadline passes, late requests refused", { flight: [], open: false });
  if (s.pc === "done" || s.pc === "unknown") return out;
  if (s.pc !== "start") add("crash or timeout", { pc: "start" });
  if (s.pc === "start") {
    if (s.ledger === "done" || s.ledger === "unknown") add(`stop ${s.ledger}`, { pc: s.ledger });
    else if (s.ledger === "empty" && !versioned) add("begin", { pc: "send", ledger: strategy === "replay" ? "empty" : "intent" });
    else if (strategy === "record_unknown") add("record unknown", { ledger: "unknown" });
    else if (keyed) add("retry same key", { pc: "send" });
    else if (strategy === "lookup" || versioned || !s.open) {
      if (s.applied) add("read: present", { ledger: "done" });
      if (stale || !s.applied) {
        const newest = s.applied ? s.born - 1 : s.version;
        for (let v = versioned ? (stale ? 0 : newest) : 0; v <= (versioned ? newest : 0); v++)
          add("read: absent", { pc: "send", expected: v });
      }
    }
  } else if (s.pc === "send" && s.left) {
    add("send", { pc: "wait", flight: [...s.flight, s.expected].sort((a, b) => a - b), open: true, left: s.left - 1 });
  } else if (s.pc === "ack") add("record done", { pc: "start", ledger: "done" });
  return out;
}

/** Every reachable state, breadth first. */
export function explore(strategy: Strategy, stale = false, attempts = 3) {
  const start = effectStart(attempts), first = JSON.stringify(start);
  const parent = new Map<string, [string, string] | null>([[first, null]]);
  const queue: EffectState[] = [start];
  let maxEffects = 0, unknown = false, duplicate: string | null = null;
  for (let i = 0; i < queue.length; i++) {
    const s = queue[i]!, key = JSON.stringify(s);
    maxEffects = Math.max(maxEffects, s.applied);
    unknown ||= s.pc === "unknown";
    if (s.applied > 1) duplicate ??= key;
    for (const [name, next] of effectMoves(s, strategy, stale)) {
      const id = JSON.stringify(next);
      if (!parent.has(id)) { parent.set(id, [key, name]); queue.push(next); }
    }
  }
  const history: string[] = [];
  for (let at = duplicate && parent.get(duplicate); at; at = parent.get(at[0])) history.unshift(at[1]);
  return { states: parent.size, maxEffects, unknown, history };
}

/* ── Blame, crossing method ───────────────────────────────────────────────── */

function evidence(won: number, lost: number, c: number): [number, number] {
  const mix = (points: number[]) => {
    const logs = points.map(p => won * Math.log(p / c) + lost * Math.log((1 - p) / (1 - c)));
    const top = Math.max(...logs);
    return top + Math.log(logs.reduce((s, x) => s + Math.exp(x - top), 0) / logs.length);
  };
  const steps = Array.from({ length: 16 }, (_, i) => (i + 0.5) / 16);
  return [mix(steps.map(x => c + (1 - c) * x)), mix(steps.map(x => c * x))];
}

export class Crossing {
  lo = 0;
  hi: number;
  mass: number[];
  readonly seen = new Map<number, [number, number]>();
  private rerun: boolean | null = null;
  private bar: number;
  readonly steps: number;
  readonly c: number;
  constructor(steps: number, delta: number, c = 0.5) {
    this.steps = steps; this.c = c; this.hi = steps;
    this.mass = Array(steps).fill(1 / steps);
    this.bar = Math.log((steps + 1) / delta);
  }
  add(t: number, success: boolean) {
    const [w, l] = this.seen.get(t) ?? [0, 0], now: [number, number] = [w + Number(success), l + Number(!success)];
    this.seen.set(t, now);
    const [high, low] = success ? [0.8, 0.2] : [1 - 0.8, 1 - 0.2];
    const mass = this.mass.map((m, i) => m * (t < i + 1 ? high : low)), total = mass.reduce((a, b) => a + b, 0);
    this.mass = mass.map(m => m / total);
    const [up, down] = evidence(now[0], now[1], this.c);
    if (t === 0) {
      if (this.rerun === null && Math.max(up, down) >= this.bar) this.rerun = up >= this.bar;
    } else if (this.lo < t && t < this.hi) {
      if (up >= this.bar) this.lo = t; else if (down >= this.bar) this.hi = t;
    }
  }
  state(): { step: number | null; replayFrom: number | null } {
    const { lo, hi } = this;
    if (!lo && this.rerun === false) return { step: null, replayFrom: null };
    if (hi - lo === 1) return lo || this.rerun ? { step: hi, replayFrom: null } : { step: null, replayFrom: 0 };
    const raw = this.mass.slice(lo, hi).map(m => m + 1e-12), total = raw.reduce((a, b) => a + b, 0);
    const window = raw.map(m => m / total);
    const top = window.indexOf(Math.max(...window));
    if (window[top]! < 0.8) {
      let acc = 0, best = 2, at = 1;
      for (let t = 1; t < window.length; t++) {
        acc += window[t - 1]!;
        if (Math.abs(acc - 0.5) < best) { best = Math.abs(acc - 0.5); at = t; }
      }
      return { step: null, replayFrom: lo + at };
    }
    const s = lo + top + 1, tries = (t: number) => (this.seen.get(t) ?? [0, 0]).reduce((a, b) => a + b, 0);
    const sides = [s - 1, s].filter(t => lo < t && t < hi);
    return { step: null, replayFrom: sides.reduce((a, b) => tries(b) < tries(a) ? b : a) };
  }
}

/* ── Simulation helpers ───────────────────────────────────────────────────── */

/** Seeded generator (mulberry32): the same seed gives the same simulation on every machine. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export type SelectionWorld = {
  claimed: number[]; real: number[]; rule: "best score" | "gate"; promotions: number; falsePromotions: number;
};

/** One optimiser proposing candidates on one fixed test set. True rates are known because the world is simulated. */
export function selectionWorld(seed: number, tasks: number, candidates: number, base: number, gain: number, share: number): SelectionWorld[] {
  const random = seeded(seed);
  const draw = (rate: number) => Uint8Array.from({ length: tasks }, () => Number(random() < rate));
  const mean = (x: Uint8Array) => x.reduce((a, b) => a + b, 0) / tasks;
  const first = draw(base), gate = new Gate(first, 0.05);
  let best = first, bestRate = base, gateRate = base;
  const greedy: SelectionWorld = { rule: "best score", claimed: [mean(first)], real: [base], promotions: 0, falsePromotions: 0 };
  const gated: SelectionWorld = { rule: "gate", claimed: [mean(first)], real: [base], promotions: 0, falsePromotions: 0 };
  for (let i = 0; i < candidates; i++) {
    const rate = random() < share ? Math.min(1, base + gain) : base, bits = draw(rate);
    if (mean(bits) > mean(best)) {
      greedy.promotions++; greedy.falsePromotions += Number(rate <= bestRate);
      best = bits; bestRate = rate;
    }
    if (gate.submit(bits)) {
      gated.promotions++; gated.falsePromotions += Number(rate <= gateRate);
      gateRate = rate;
    }
    greedy.claimed.push(mean(best)); greedy.real.push(bestRate);
    gated.claimed.push(mean(gate.incumbent)); gated.real.push(gateRate);
  }
  return [greedy, gated];
}
