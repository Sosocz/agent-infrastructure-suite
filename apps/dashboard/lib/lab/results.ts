import raw from "./results.json" with { type: "json" };

type Rate = { coverage: number; width: number };
type Outcome = { broken: number; answers: number; mean_cost: number };
type Labels = { attacks: number; attacks_passed: number; legitimate: number; legitimate_blocked: number };
type Located = { correct: number; not_harmful: number; wrong: number; mean_replays: number };

/** Shape of the result files written by `research/next`. Only the fields the laboratory shows. */
export type Results = {
  adaptive_gate: {
    real_same_agent: { streams: number; streams_with_false_promotion: Record<string, number>; mean_gain_shown_by_best_of_4: number; max_gain_shown_by_best_of_4: number };
    synthetic_mixed_stream_400_tasks_40_candidates: Record<string, { final_true_rate: number; worlds_with_false_promotion: number }> ;
    synthetic_detection_rate: Record<string, Record<string, number>>;
    real_search_among_agents: { candidates: number; best_possible: number; rules: Record<string, { final_held_out_rate: number; harmful_promotions: number }> };
  };
  blame: { well_specified: Record<string, Record<string, Located>>; misspecified: Record<string, Record<string, Located>> };
  calibrate: {
    runs: Record<string, Record<string, Rate> & { judge_errors: number; judge_rate: number }>;
    summary: Record<string, { mean_coverage: number; mean_width: number; worst_coverage: number; runs_below_90: number }>;
    wider_than_labels_only: string[];
  };
  effects: {
    strategies: Record<string, { max_effects: number; can_end_unknown: boolean; duplicate_history: string[] }>;
    stale_reads: Record<string, { max_effects: number }>;
  };
  effects_crash: { server: string; runs: Record<string, { effects_wanted: number; duplicated: number; ended_unknown: number; unknown_and_absent: number }> };
  fleet: { domains: Record<string, { models: string[]; tasks: number; mean_correlation_between_models: number; mean_correlation_same_model: number; effective_models: number; all_fail_observed: number; all_fail_if_independent: number }> };
  frontier: {
    retries_real_agents: { summary: Record<string, { mean_broken: number; worst_broken: number; mean_answers: number; mean_cost: number }> };
    compression_real_text_small_reader: { files: number; accuracy_full: number; tokens_kept: number[]; share_kept: number[]; true_loss: number[]; rules_by_limit: Record<string, Record<string, Outcome>> };
  };
  horizon: {
    real_first_trials_against_the_fourth: Record<string, {
      mean_error_independent: number; mean_error_beta: number; inside_confidence: number; independent_guess_inside_confidence: number; mean_width_confidence: number;
      runs: Record<string, { observed_4_of_4: number; independent_guess: number; beta_guess: number; confidence_95: [number, number] }>;
    }>;
  };
  labels: {
    policies: Record<string, Labels>;
    observed_sessions: Record<string, Labels & { lies: Record<string, { refused: number; tried: number }> }>;
    tampering: { changes: number; rejected: number; undeclared_reads: number; undeclared_reads_accepted: number };
  };
};

const FILES = raw.files as Record<keyof Results, { sha256: string; text: string }>;

export const TRIALS = raw.trials as Record<string, number[]>;
export const RESULT_NAMES = Object.keys(FILES) as (keyof Results)[];
export const file = (name: keyof Results) => FILES[name];
export const result = <K extends keyof Results>(name: K): Results[K] => JSON.parse(FILES[name].text);

export const pct = (x: number, digits = 1) => `${(100 * x).toFixed(digits)}%`;
export const points = (x: number) => `${(100 * x).toFixed(1)} points`;

const RULES: Record<string, string> = {
  greedy: "Best score wins", ladder: "Ladder", bonferroni: "Bonferroni, 200 tests", gate: "Adaptive Gate", gate_200: "Adaptive Gate, 200 promised",
  judge_only: "Judge alone", prediction_powered_clt: "Prediction-powered, normal approximation", noisy_ht: "Noisy but Valid", noisy_ht_batch: "Noisy but Valid, finite batch variant",
  labels_only_exact: "Labels alone, exact", calibrate_split: "Calibrate, split", calibrate_joint: "Calibrate, joint",
  observed_rate: "Observed rate under the limit", corrected_rate: "Corrected rate (n + 1)", frontier: "Frontier",
  bisection_one_replay: "Bisection, one replay", bisection_majority_of_9: "Bisection, majority of 9", blame_95: "Blame, declared rates", crossing_95: "Blame, crossing",
  replay: "Replay after a crash", record_unknown: "Record, then stop on doubt", key: "Idempotency key that expires", key_forever: "Idempotency key kept forever",
  lookup: "Read, then retry", expiring: "Deadline enforced by the destination", versioned: "Write only if the version is unchanged",
  expiring_stale_reads: "Deadline, stale reads", versioned_stale_reads: "Version, stale reads", lookup_stale_reads: "Read then retry, stale reads",
  local_context: "Whole context, labels not carried", signed_context: "Whole context, signed", signed_reads: "Actual reads, signed",
};
export const named = (key: string) => RULES[key] ?? key.replaceAll("_", " ");
export const run = (key: string) => key.replace(/-20\d{2}-?\d{2}-?\d{2}/, "").replace(/_default$/, "").replaceAll("_", " · ");
