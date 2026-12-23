"use client";
import { useActionState } from "react";
import { accountPassword } from "../../actions.ts";

export function PasswordForm() {
  const [state, action, pending] = useActionState(accountPassword, undefined);
  return <form action={action} className="form">
    <label>Current password<input name="current_password" type="password" autoComplete="current-password" required maxLength={256} /></label>
    <label>New password<input name="new_password" type="password" autoComplete="new-password" minLength={12} maxLength={256} required /></label>
    <label>Confirm new password<input name="confirmation" type="password" autoComplete="new-password" minLength={12} maxLength={256} required /></label>
    <button disabled={pending}>{pending ? "Updating…" : "Change password"}</button>
    {state?.error ? <p className="alert" role="alert">{state.error}</p> : null}
    {state?.info ? <p role="status">{state.info}</p> : null}
  </form>;
}

