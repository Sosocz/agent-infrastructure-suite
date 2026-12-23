// Pure formatting, no dependency: shows only what the API returns, never a flattering rounding.

export const EMPTY = "—";

/** Integer micro-units -> exact amount (2 to 6 decimals), never through a float. */
export function money(micros: number | null | undefined): string {
  if (micros === null || micros === undefined || !Number.isInteger(micros)) return EMPTY;
  const sign = micros < 0 ? "-" : "";
  const digits = Math.abs(micros).toString().padStart(7, "0");
  const units = digits.slice(0, -6);
  const decimals = digits.slice(-6).replace(/0+$/, "").padEnd(2, "0");
  return `${sign}${Number(units).toLocaleString("en-US")}.${decimals}`;
}

/**
 * Exact fraction {num, den} in micro-units (strings, see engines.economics.unit_cost) -> amount truncated
 * to the micro-unit. `exact` = false when truncation dropped part of the value.
 */
export function fraction(value: { num: string; den: string } | null | undefined): { text: string; exact: boolean } {
  if (!value) return { text: EMPTY, exact: true };
  try {
    const num = BigInt(value.num);
    const den = BigInt(value.den);
    if (den <= 0n || num < 0n) return { text: EMPTY, exact: true };
    const micros = num / den;
    if (micros > BigInt(Number.MAX_SAFE_INTEGER)) return { text: EMPTY, exact: false };
    return { text: money(Number(micros)), exact: num % den === 0n };
  } catch {
    return { text: EMPTY, exact: true };
  }
}

/** Ratio [0,1] -> truncated percentage (never rounded up: 99.999% stays 99.99%). */
export function percent(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined || !Number.isFinite(ratio)) return EMPTY;
  const hundredths = Math.floor(ratio * 10000 + 1e-9);
  const whole = Math.floor(hundredths / 100);
  const rest = hundredths % 100;
  return rest === 0 ? `${whole}%` : `${whole}.${rest.toString().padStart(2, "0").replace(/0$/, "")}%`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return EMPTY;
  return d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "medium", timeZone: "UTC" }) + " UTC";
}

export const STATUS_LABELS: Record<string, string> = {
  open: "Open",
  closed: "Closed",
  complete: "Complete",
  incomplete: "Incomplete",
};

export const VIOLATION_LABELS: Record<string, string> = {
  critical_missing: "Critical obligation without proof",
  coverage: "Coverage below threshold",
  deadline: "Deadline exceeded",
  cost: "Maximum cost exceeded",
  cost_unconfirmed: "Cost not confirmed (unbilled spend)",
  review: "Human review missing",
  format: "Output format not compliant",
  job_open: "Mission not closed",
  evidence_conflict: "Contradictory evidence",
  sample_audit_incomplete: "Sample audit not concluded",
  sample_audit_refuted: "Sample audit refuted the coverage claim",
};

export const DECISION_LABELS: Record<string, string> = {
  accept: "Accepted",
  reject: "Rejected",
  unknown: "Pending",
};

export function label(map: Record<string, string>, key: string): string {
  return map[key] ?? key;
}
