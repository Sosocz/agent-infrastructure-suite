/** Reading of the declarative pages of `research/next`. Pure functions, no engine-specific code. */

export type Format = "pct" | "pts" | "num" | "int" | "yes" | "text" | "list" | "table";
export type Kind = "real" | "fault" | "model" | "synthetic";
export type Column = { label: string; at: string; as: Format };
export type Access = "outcomes" | "text" | "agent" | "states";
export type Finding = { kind: "result" | "negative"; status?: "exploratory" | "confirmed"; origin?: "published" | "reproduced" | "ais"; text: string; values: { result: string; at: string; as: Format }[] };
export type Figure = {
  kind: "bars" | "interval" | "line" | "record"; title: string; evidence: Kind; result: string; at: string;
  columns: Column[]; note?: string; target?: number; x?: { at: string; label: string };
};
export type Control = { at: string; label: string } & (
  { control: "slider"; min: number; max: number; step: number } | { control: "choice"; options: string[] } | { control: "toggle" } | { control: "json" });
export type Page = {
  lab: 1; order: number; access?: Access; id: string; title: string; question: string; summary: string; equation: string;
  findings: Finding[]; figures: Figure[]; limits: string[]; prior: [string, string][]; bench: string[]; files: string[];
  form?: Control[]; examples?: { name: string; payload: Json }[]; show?: Column[];
  sweep?: { at: string; label: string; values: number[]; lines: Column[] }; trace?: { at: string; label: string; threshold: number };
  engine: { id: string; version: string; status: string; guarantee: string; timeout_seconds: number } | null; code_sha256: string | null;
};
export type Results = Record<string, { sha256: string; text: string }>;
export type Entry = { id: string; hypothese: string; nature: string; maturite: string; limite: string };
export type State = "untested" | "being_tested" | "supported" | "refuted" | "archived";
export type Hypothesis = { id: string; state: State; page?: string; claim: string; why: string; test: string; sources: [string, string][] };
export type Catalogue = { catalogue: 1; pages: Page[]; hypotheses: Hypothesis[]; skipped: { id: string; why: string }[]; registry: Entry[]; results: Results };
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

export const EVIDENCE: Record<Kind, { label: string; tone: string; means: string }> = {
  real: { label: "Real data", tone: "ok", means: "Recorded runs of real agents, a real local model, or real files. Drawn again to test methods, never invented." },
  fault: { label: "Real system, injected faults", tone: "ok", means: "Real processes and a real database. We caused the crashes: their frequency describes the harness, not production." },
  model: { label: "Exhaustive model", tone: "info", means: "Every history of a small declared model was explored. True inside the model only." },
  synthetic: { label: "Simulation", tone: "warn", means: "Random numbers from a known law. Shows how a method behaves, not how agents behave." },
};

/** What an engine must be able to see. None of them names a model family. */
export const ACCESS: Record<Access, { label: string; means: string }> = {
  outcomes: { label: "Any system", means: "Only needs to know whether tasks succeeded and what they cost. Works with any model, any provider, or no model at all." },
  text: { label: "Any text API", means: "Needs to choose what goes into the prompt or to read the answers. Works with any provider." },
  agent: { label: "Agent loop", means: "Needs to sit between the agent and its tools or messages. A plain text API is not enough." },
  states: { label: "Model internals", means: "Needs the internal state of the model. Only possible with a model you run yourself." },
};

/** Only stated when the page says it: older findings keep no label. */
export function standing(f: Finding): string | null {
  const status = f.status === "confirmed" ? "Criterion fixed before measuring" : f.status === "exploratory" ? "Exploratory, seen before it was stated" : null;
  const origin = f.origin === "published" ? "published by others" : f.origin === "reproduced" ? "published by others, reproduced here" : null;
  return [status, origin].filter(Boolean).join(", ") || null;
}

export const STATES: Record<State, { label: string; tone: string }> = {
  untested: { label: "Not tested", tone: "warn" }, being_tested: { label: "Test under way", tone: "info" },
  supported: { label: "Supported so far", tone: "ok" }, refuted: { label: "Refuted", tone: "bad" },
  archived: { label: "Not demonstrated, archived", tone: "warn" },
};

/** How far a page is from a product. Read from what was measured, never declared by the engine itself. */
export function stage(page: Page): { label: string; means: string } {
  const real = page.figures.some(f => f.evidence === "real" || f.evidence === "fault");
  if (!page.engine) return { label: "Study", means: "A measurement without a reusable engine." };
  return real ? { label: "Prototype, measured on real data", means: "The engine runs and was compared with usual methods on recorded data. It is not part of any product." }
    : { label: "Prototype, not measured on real data", means: "The engine runs. Its behaviour is only known in simulation or inside a declared model." };
}

const parts = (pointer: string) => pointer.split("/").slice(1).map(p => p.replaceAll("~1", "/").replaceAll("~0", "~"));

/** JSON pointer (RFC 6901). Undefined when nothing is there. */
export function at(value: unknown, pointer: string): unknown {
  let v = value;
  for (const key of parts(pointer)) {
    if (v === null || typeof v !== "object" || !Object.hasOwn(v, key)) return undefined;
    v = (v as Record<string, unknown>)[key];
  }
  return v;
}

/** Copy of `value` with one place changed. The place must exist. */
export function put(value: Json, pointer: string, next: Json): Json {
  const copy = structuredClone(value), path = parts(pointer), last = path.pop();
  if (last === undefined) return next;
  const target = at(copy, path.map(p => "/" + p.replaceAll("~", "~0").replaceAll("/", "~1")).join("")) as Record<string, Json> | undefined;
  if (!target || !Object.hasOwn(target, last)) throw new Error("nothing at " + pointer);
  target[last] = next;
  return copy;
}

const trim = (x: number, digits: number) => String(Number(x.toFixed(digits)));

export function show(value: unknown, as: Format): string {
  if (value === undefined || value === null) return "none";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    if (as === "pct") return `${trim(100 * value, 1)}%`;
    if (as === "pts") return `${trim(100 * value, 1)} points`;
    if (as === "int") return Math.round(value).toLocaleString("en-US");
    return Math.abs(value) >= 1000 ? Math.round(value).toLocaleString("en-US") : value !== 0 && Math.abs(value) < 0.01 ? value.toPrecision(2) : trim(value, 2);
  }
  if (Array.isArray(value)) return value.length ? value.map(v => typeof v === "object" ? JSON.stringify(v) : show(v, "num")).join(", ") : "none";
  return typeof value === "object" ? JSON.stringify(value) : named(String(value));
}

export const sentence = (f: Finding, results: Results) =>
  f.text.replace(/\{(\d+)\}/g, (_, i) => { const v = f.values[Number(i)]!; return show(at(parsed(results, v.result), v.at), v.as); });

/** Result files are kept as the original text, so that their hash can be checked. */
export const parsed = (results: Results, name: string): unknown => results[name] ? JSON.parse(results[name].text) : undefined;

export type Row = { name: string; cells: (number | null)[] };
export function rows(f: Figure, results: Results): Row[] {
  const base = at(parsed(results, f.result), f.at), cell = (v: unknown, c: Column) => { const x = at(v, c.at); return typeof x === "number" ? x : null; };
  if (f.kind === "record") return f.columns.map(c => ({ name: c.label, cells: [cell(base, c)] }));
  if (f.kind === "line") {
    const xs = at(base, f.x!.at) as number[];
    return xs.map((x, i) => ({ name: String(x), cells: f.columns.map(c => (at(base, c.at) as number[])[i] ?? null) }));
  }
  return Object.entries(base as Record<string, unknown>)
    .filter(([, v]) => typeof v === "object" || !f.columns[0]!.at)
    .map(([name, v]) => ({ name: named(name), cells: f.columns.map(c => cell(v, c)) }));
}

const NAMES: Record<string, string> = {
  greedy: "Best score wins", ladder: "Ladder", bonferroni: "Bonferroni, 200 tests", gate: "Adaptive Gate", gate_200: "Adaptive Gate, 200 promised",
  judge_only: "Judge alone", prediction_powered_clt: "Prediction-powered, normal approximation", noisy_ht: "Noisy but Valid", noisy_ht_batch: "Noisy but Valid, finite batch variant",
  labels_only_exact: "Labels alone, exact", calibrate_split: "Calibrate, split", calibrate_joint: "Calibrate, joint",
  observed_rate: "Observed rate under the limit", corrected_rate: "Corrected rate (n + 1)", frontier: "Frontier",
  bisection_one_replay: "Bisection, one replay", bisection_majority_of_9: "Bisection, majority of 9", blame_95: "Blame, declared rates", crossing_95: "Blame, crossing",
  replay: "Replay after a crash", record_unknown: "Record, then stop on doubt", key: "Idempotency key that expires", key_forever: "Idempotency key kept forever",
  lookup: "Read, then retry", expiring: "Deadline enforced by the destination", versioned: "Write only if the version is unchanged",
  expiring_stale_reads: "Deadline, stale reads", versioned_stale_reads: "Version, stale reads", lookup_stale_reads: "Read then retry, stale reads",
  local_context: "Whole context, labels not carried", signed_context: "Whole context, signed", signed_reads: "Actual reads, signed",
  contract: "Semantic Contract", tree: "Decision tree", all_fields_table: "All fields, exact lookup", most_informative_fields: "Most informative fields, same number",
  never: "Never use it", always: "Always keep it", expires_after_200: "Expires after 200 tasks", best_of_20: "Better after 20 tries", lifecycle: "Lifecycle, 20% audits", lifecycle_alert: "Lifecycle, closer audits on alert",
};
/** Readable name of a key. Unknown keys, from engines added later, only lose their underscores and dates. */
export function named(key: string): string {
  if (NAMES[key]) return NAMES[key];
  const text = key.replace(/-20\d{2}-?\d{2}-?\d{2}/, "").replace(/_default$/, "").replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Refuses anything that is not a catalogue of a known version. Pages of another version are left out, not guessed. */
export function readCatalogue(value: unknown): Catalogue {
  const c = value as Catalogue;
  if (c?.catalogue !== 1 || !Array.isArray(c.pages) || typeof c.results !== "object") throw new Error("unknown catalogue");
  const known = c.pages.filter(p => p.lab === 1 && /^[a-z][a-z0-9_]*$/.test(p.id) && p.prior.every(([, url]) => url.startsWith("https://")));
  const open = (c.hypotheses ?? []).filter(h => Object.hasOwn(STATES, h.state) && h.sources.every(([, url]) => url.startsWith("https://")));
  return { ...c, pages: known, hypotheses: open, registry: c.registry ?? [], skipped: c.skipped ?? [] };
}

/** Ends of the axis of an interval chart: round, holding every value, always with zero. */
export function span(values: (number | null | undefined)[]): [number, number] {
  const known = values.filter(v => typeof v === "number"), round = (v: number) => v <= 0 ? 0 : [.05, .1, .2, .3, .4, .5].find(x => x >= v) ?? Math.ceil(v);
  const low = 0 - round(-Math.min(0, ...known)), high = round(Math.max(0, ...known));
  return [low || 0, high || (low ? 0 : 1)];
}
