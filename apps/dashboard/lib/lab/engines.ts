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
