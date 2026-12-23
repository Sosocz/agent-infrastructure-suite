import Link from "next/link";

import { LoginForm } from "../forms.tsx";

export default function Login() {
  return (
    <section className="auth"><div className="card">
      <h1>Sign in</h1>
      <LoginForm />
      <p className="muted">New here? <Link href="/signup">Create an account</Link></p>
    </div></section>
  );
}
