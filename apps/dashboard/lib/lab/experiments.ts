import { EQUATIONS } from "./math.ts";
import { named, pct, points, result, type Results } from "./results.ts";

/** What stands behind a number. A page may carry several; each figure carries its own. */
export const EVIDENCE = {
  real: { label: "Real data", tone: "ok", means: "Recorded runs of real agents, or real files. Drawn again to test methods, never invented." },
  fault: { label: "Real system, injected faults", tone: "ok", means: "Real processes and a real database. We caused the crashes, so their frequency describes the harness, not production." },
  model: { label: "Exhaustive model", tone: "info", means: "Every history of a small declared model was explored. True inside the model only." },
  synthetic: { label: "Simulation", tone: "warn", means: "Random numbers from a known law. Shows how a method behaves, not how agents behave." },
  live: { label: "Computed on your input", tone: "accent", means: "Calculated in your browser from what you set. Not a measurement." },
  example: { label: "Example", tone: "neutral", means: "Invented to explain a mechanism." },
} as const;
export type Evidence = keyof typeof EVIDENCE;

export type Experiment = {
  id: keyof typeof EQUATIONS; name: string; question: string; short: string; evidence: Evidence[];
  finding: () => string; negative: () => string; limits: string[]; assumptions: string[];
  files: (keyof Results)[]; bench: string[]; engine: string | null; prior: [string, string][];
};

const gate = () => result("adaptive_gate"), sure = () => result("calibrate").summary;
const crash = () => result("effects_crash").runs, hard = () => result("blame").well_specified["steps=128,success_without_error=0.7,with_error=0.2"]!;

export const EXPERIMENTS: Experiment[] = [
  {
    id: "effects", name: "Effects", short: "Resume after a crash without doing the thing twice.",
    question: "An agent crashed while paying, booking or writing. Can it retry safely?",
    evidence: ["model", "fault", "live"],
    finding: () => `${crash().replay!.duplicated} of ${crash().replay!.effects_wanted} effects were doubled by a plain replay, ${crash().versioned!.duplicated} by a write conditioned on the version.`,
    negative: () => `Reading before retrying is not enough: ${crash().lookup!.duplicated} duplicates. A deadline fails too when reads are out of date: ${crash().expiring_stale_reads!.duplicated}.`,
    limits: ["A destination that only accepts blind writes cannot be made exact by any client.", "The model allows three attempts and one other writer.", "Crash frequencies come from the test harness."],
    assumptions: ["The worker's own record is durable.", "The destination applies each request atomically.", "The version strategy needs an atomic compare-and-write at the destination."],
    files: ["effects", "effects_crash"], bench: ["bench_effects.py", "crash_effects.py"], engine: "effects",
    prior: [["Stripe, idempotent requests", "https://docs.stripe.com/api/idempotent_requests"], ["RFC 9110, If-Match", "https://www.rfc-editor.org/rfc/rfc9110#name-if-match"]],
  },
  {
    id: "judge", name: "Calibrate", short: "A guaranteed success rate from a judge that makes mistakes.",
    question: "A cheap judge scored every run. How far can its number be trusted?",
    evidence: ["real", "live"],
    finding: () => `With 60 exact labels per batch, Calibrate covers the truth in ${pct(sure().calibrate_joint!.mean_coverage)} of draws, with intervals ${points(sure().labels_only_exact!.mean_width - sure().calibrate_joint!.mean_width)} narrower than labels alone.`,
    negative: () => `It is wider than labels alone on ${result("calibrate").wider_than_labels_only.length} of ${Object.keys(result("calibrate").runs).length} batches, where the judge is often wrong. The judge is a deterministic check, not a language model.`,
    limits: ["No test yet with a language-model judge and human labels.", "The guarantee concerns the finished batch, not future runs."],
    assumptions: ["Labelled runs are drawn at random from the batch.", "Labels are exact."],
    files: ["calibrate"], bench: ["bench_calibrate.py"], engine: "calibrate",
    prior: [["Noisy but Valid", "https://arxiv.org/abs/2601.20913"], ["Prediction-powered inference", "https://arxiv.org/abs/2301.09633"]],
  },
  {
    id: "selection", name: "Adaptive Gate", short: "Promote an agent only when the gain is real.",
    question: "An optimiser tries many versions on the same tests. Is the winner better, or lucky?",
    evidence: ["real", "synthetic", "live"],
    finding: () => `On identical real agents, "best score wins" made a false promotion in ${gate().real_same_agent.streams_with_false_promotion.greedy} of ${gate().real_same_agent.streams} streams, the gate in ${gate().real_same_agent.streams_with_false_promotion.gate}.`,
    negative: () => { const m = gate().synthetic_mixed_stream_400_tasks_40_candidates; return `Caution costs progress. In the mixed simulation the gate ends at ${pct(m.gate!.final_true_rate)} true success, against ${pct(m.greedy!.final_true_rate)} for "best score wins" and ${pct(m.bonferroni!.final_true_rate)} for Bonferroni.`; },
    limits: ["Detection falls quickly with few tasks.", "Leaked tasks or undeclared families of tasks break the guarantee."],
    assumptions: ["Tasks are independent draws.", "The optimiser sees only promoted or not promoted.", "Outcomes are 0 or 1."],
    files: ["adaptive_gate"], bench: ["bench_gate.py"], engine: "adaptive_gate",
    prior: [["The Ladder, Blum and Hardt", "https://arxiv.org/abs/1502.04585"], ["Graphical testing, Bretz et al.", "https://doi.org/10.1002/sim.3495"]],
  },
  {
    id: "reliability", name: "Horizon", short: "What a few trials say about many repetitions.",
    question: "The agent passed 3 times out of 3. Will it pass 30 times in a row?",
    evidence: ["real", "synthetic", "live"],
    finding: () => { const r = result("horizon").real_first_trials_against_the_fourth["trials_shown=3"]!; return `From three trials per task, multiplying the average rate misses the observed four-in-a-row share by ${points(r.mean_error_independent)} on average. The bounds contain it on ${r.inside_confidence} of ${Object.keys(r.runs).length} runs.`; },
    negative: () => { const r = result("horizon").real_first_trials_against_the_fourth["trials_shown=3"]!; return `A simple Beta fit is closer (${points(r.mean_error_beta)}), without any guarantee. The bounds are wide: ${points(r.mean_width_confidence)} on average.`; },
    limits: ["Far horizons stay almost unknown with few trials. That is a fact about the data, not a defect of the method.", "The observed share is itself measured on a limited number of tasks."],
    assumptions: ["Tasks are independent draws.", "Trials of one task are independent, with a fixed rate."],
    files: ["horizon"], bench: ["bench_horizon.py"], engine: "horizon",
    prior: [["tau-bench, pass^k", "https://arxiv.org/abs/2406.12045"]],
  },
  {
    id: "budget", name: "Frontier", short: "The cheapest setting whose loss is certified.",
    question: "Shorter context, fewer retries, smaller model. How far can cost go down?",
    evidence: ["real", "live"],
    finding: () => { const s = result("frontier").retries_real_agents.summary; return `Choosing the cheapest setting whose observed loss looks fine breaks the promise ${pct(s.observed_rate!.mean_broken)} of the time on real agents, and ${pct(s.observed_rate!.worst_broken)} in the worst case. Frontier: ${pct(s.frontier!.mean_broken)} and ${pct(s.frontier!.worst_broken)}, for a 5% limit.`; },
    negative: () => `With 114 tasks and a tight limit it often gives no answer: ${pct(result("frontier").retries_real_agents.summary.frontier!.mean_answers)} of draws end with a choice.`,
    limits: ["The compression test uses a small word classifier as reader, not a language model.", "The order of settings must be fixed before seeing losses."],
    assumptions: ["Units are independent draws from the future population.", "Losses are exact."],
    files: ["frontier"], bench: ["bench_frontier.py"], engine: "frontier",
    prior: [["Learn then Test", "https://arxiv.org/abs/2110.01052"], ["Conformal risk control", "https://arxiv.org/abs/2208.02814"]],
  },
  {
    id: "diagnosis", name: "Blame", short: "Which step made the run fail, with a stated risk.",
    question: "A run of 128 steps failed. Where did it go wrong?",
    evidence: ["synthetic", "live"],
    finding: () => `On 128 steps with unreliable replays, plain bisection finds the step ${pct(hard().bisection_one_replay!.correct)} of the time, the crossing method ${pct(hard().crossing_95!.correct)}.`,
    negative: () => `It needs ${hard().crossing_95!.mean_replays} replays on average instead of ${hard().bisection_one_replay!.mean_replays}. No real agent has been replayed yet.`,
    limits: ["Simulation only.", "When an error was repaired and another followed, it names one of them, not always the last."],
    assumptions: ["The run can be restarted from any step.", "Replays are independent."],
    files: ["blame"], bench: ["bench_blame.py"], engine: "blame",
    prior: [["Which agent causes failures, and when", "https://arxiv.org/abs/2505.00212"], ["Noisy binary search, Horstein 1963", "https://doi.org/10.1109/TIT.1963.1057832"]],
  },
  {
    id: "labels", name: "Labels", short: "Carry trust and secrecy from one agent to the next.",
    question: "An untrusted document entered the chain. Who may still act on the result?",
    evidence: ["synthetic", "example"],
    finding: () => { const p = result("labels").policies; return `When labels are lost between organisations, ${p.local_context!.attacks_passed} of ${p.local_context!.attacks} attacks pass. With signed labels, ${p.signed_context!.attacks_passed}.`; },
    negative: () => { const l = result("labels").observed_sessions["4"]!.lies.read_in_a_previous_session!; return `A signature does not prove honesty. Something read in one session and written in another is never caught: ${l.tried - l.refused} of ${l.tried} accepted.`; },
    limits: ["The reference is the same graph rule as the method, so the zero on attacks checks the code more than the world.", "An observer outside the producer is required."],
    assumptions: ["All reads of a session go through the observer.", "Keys are not shared."],
    files: ["labels"], bench: ["bench_labels.py"], engine: "labels",
    prior: [["FIDES", "https://arxiv.org/abs/2505.23643"], ["Myers and Liskov, 1997", "https://doi.org/10.1145/268998.266669"]],
  },
  {
    id: "fleet", name: "Shared failures", short: "Different models fail on the same tasks.",
    question: "Three models check each other. Is that three opinions?",
    evidence: ["real", "live"],
    finding: () => Object.entries(result("fleet").domains).map(([k, d]) => `${k}: ${d.models.length} models count as ${d.effective_models}`).join(", ") + ".",
    negative: () => "A measurement on three models and three domains, without confidence interval. It says nothing about other models.",
    limits: ["One trial per model and task.", "Correlation also contains the difficulty of the task, which no model choice removes."],
    assumptions: ["Runs of one domain share their tasks."],
    files: ["fleet"], bench: ["bench_fleet.py"], engine: null,
    prior: [["Nine judges, two effective votes", "https://arxiv.org/abs/2605.29800"]],
  },
  {
    id: "propagation", name: "Propagation", short: "What falls when a source turns out to be false.",
    question: "One source is withdrawn. Which conclusions must be reviewed?",
    evidence: ["example", "live"],
    finding: () => "A conclusion with a second, intact justification survives. Only the others need review.",
    negative: () => "This graph is invented. The rule is the one AIS applies to its web of conclusions, on a much smaller case.",
    limits: ["Only declared dependencies are followed. An undeclared one stays invisible."],
    assumptions: ["Dependencies are complete.", "A premise is either supported or not."],
    files: [], bench: [], engine: null,
    prior: [["Doyle, truth maintenance, 1979", "https://doi.org/10.1016/0004-3702(79)90008-0"]],
  },
];
export const experiment = (id: string) => EXPERIMENTS.find(e => e.id === id);
export { named };
