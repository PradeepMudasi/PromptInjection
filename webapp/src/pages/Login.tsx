import { useState, type FormEvent } from "react";
import {
  ArrowRight,
  LockKeyhole,
  Layers3,
  ScanLine,
  Workflow,
} from "lucide-react";
import { client, post, message, type User } from "../api/client";
import { Brand, Notice } from "../ui";
export default function Login({
  onLogin,
  expired,
}: {
  onLogin: (token: string, user: User) => void;
  expired: boolean;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await client("")<{ access_token: string }>(
        "/api/auth/login",
        post(Object.fromEntries(fields)),
      );
      const user = await client(result.access_token)<User>("/api/auth/me");
      onLogin(result.access_token, user);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <aside className="loginbrand">
        <Brand />
        <section>
          <div className="eyebrow">Security operations</div>
          <h1>
            Industrial security
            <br />
            console
          </h1>
          <div className="loginfeatures">
            <span>
              <ScanLine />
              Threat inspection
            </span>
            <span>
              <Layers3 />
              Scoped industrial knowledge
            </span>
            <span>
              <Workflow />
              Workflow authorization
            </span>
          </div>
        </section>
        <small>SentinelAI / Operator workspace</small>
      </aside>
      <section className="loginside">
        <form onSubmit={submit}>
          <div className="signinicon">
            <LockKeyhole size={22} />
          </div>
          <h2>Sign in to SentinelAI</h2>
          <p>Use your assigned workspace credentials.</p>
          {(error || expired) && (
            <Notice>{error || "Your session expired. Sign in again."}</Notice>
          )}
          <label>
            Username
            <input
              name="username"
              required
              autoComplete="username"
              autoFocus
              maxLength={128}
            />
          </label>
          <label>
            Password
            <input
              name="password"
              required
              type="password"
              autoComplete="current-password"
              maxLength={1024}
            />
          </label>
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
            <ArrowRight size={16} />
          </button>
        </form>
      </section>
    </main>
  );
}
