import { me } from "@/lib/api.ts";
import { PasswordForm } from "./password.tsx";

export default async function Account() {
  const profile = await me();
  if (!profile.ok) return <p role="alert" className="alert">{profile.message}</p>;
  return <section><h1>Account</h1><p>{profile.data.user.email}</p>
    <p>{profile.data.user.email_verified ? "Email address verified." : "Verify your address from Overview before creating API keys."}</p>
    <div className="panel"><h2>Change your password</h2>
      <p>Use at least 12 characters. A successful change ends the other sessions on this account.</p>
      <PasswordForm />
    </div>
  </section>;
}

