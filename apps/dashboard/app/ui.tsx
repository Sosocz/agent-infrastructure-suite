import { DECISION_LABELS, STATUS_LABELS, VIOLATION_LABELS, label } from "@/lib/format.ts";
import type { ContractCheck } from "@/lib/api.ts";

const DECISION_TONE: Record<string, string> = { accept: "ok", reject: "bad", unknown: "info" };

/** Three-state decision when the API provides it, else falls back on `valid`. */
export function Decision({ contract }: { contract: ContractCheck }) {
  const decision = contract.decision ?? (contract.valid ? "accept" : "reject");
  return <span className={`badge ${DECISION_TONE[decision] ?? "info"}`}>{label(DECISION_LABELS, decision)}</span>;
}

const STATUS_TONE: Record<string, string> = { complete: "ok", incomplete: "bad", open: "info", closed: "warn" };

export function Status({ value }: { value: string }) {
  return <span className={`badge ${STATUS_TONE[value] ?? "info"}`}>{label(STATUS_LABELS, value)}</span>;
}

export function ContractBadge({ contract }: { contract?: ContractCheck }) {
  if (!contract) return <span className="muted">—</span>;
  if (contract.valid || contract.decision === "unknown" || !contract.violations.length) return <Decision contract={contract} />;
  return (
    <span className="badge bad" title={contract.violations.map((v) => label(VIOLATION_LABELS, v)).join(", ")}>
      {`${contract.violations.length} violation${contract.violations.length > 1 ? "s" : ""}`}
    </span>
  );
}

export function Problem({ message, neutral = false }: { message: string; neutral?: boolean }) {
  return (
    <div className={neutral ? "alert neutral" : "alert"} role={neutral ? undefined : "alert"}>
      {message}
    </div>
  );
}
