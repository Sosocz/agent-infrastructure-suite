import Link from "next/link";

import { SignupForm } from "../forms.tsx";

export default function Signup() {
  return (
    <section className="auth"><div className="card">
      <h1>Create your account</h1>
      <p className="muted">Create an organization, verify your address and issue scoped API keys. Current quotas and prices are available on the <Link href="/pricing">plans page</Link>.</p>
      <SignupForm />
      <p className="muted">Already registered? <Link href="/login">Sign in</Link></p>
    </div></section>
  );
}
