"use client";
import { useActionState } from "react";
import type { PlanSpec } from "@/lib/api.ts";
import { switchPlan } from "../../actions.ts";

export function PlanForm({ plans, active }: { plans: Record<string, PlanSpec>; active: string }) {
  const [state, action, pending] = useActionState(switchPlan, undefined);
  const choices = Object.entries(plans).filter(([,plan]) => plan.self_service);
  if (!choices.length) return null;
  return <section className="panel"><h2>Manage your plan</h2><p>Choose an operator-approved self-service plan. Paid plan activation uses a payment provider or an operator agreement.</p>
    <form action={action} className="form"><label>Plan<select name="plan" defaultValue={choices.some(([id]) => id === active) ? active : choices[0][0]}>
      {choices.map(([id,plan]) => <option value={id} key={id}>{plan.label}</option>)}</select></label>
      <label className="check"><input name="confirm" type="checkbox" required /> Apply the selected plan immediately. Monthly usage and credit history are retained.</label>
      <button disabled={pending}>{pending ? "Updating…" : "Switch plan"}</button>
      {state?.error ? <p className="alert" role="alert">{state.error}</p> : null}
      {state?.info ? <p role="status">{state.info}</p> : null}
    </form>
  </section>;
}

