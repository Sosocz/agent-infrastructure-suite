import { VerifyForm } from "../forms.tsx";

export default async function Verify({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token } = await searchParams;
  return (
    <section className="auth"><div className="card">
      <h1>Verify your email</h1>
      {token ? (
        <>
          <p className="muted">Confirm to verify the address linked to this code.</p>
          <VerifyForm token={token} label="Confirm my email" />
        </>
      ) : (
        <p className="alert">This link has no verification code.</p>
      )}
    </div></section>
  );
}
