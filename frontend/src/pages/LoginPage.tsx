import { useState, type FormEvent } from "react";
import { login, type LoginResponse } from "../api/auth";
import { Alert } from "../components/common";
import { OcbcLogo } from "../components/OcbcLogo";
import "../styles/login.css";

/**
 * The background's knowledge-network pattern: dots, with a line between any two that are close.
 * Positions come from a fixed seed, so it looks the same every time (from the Ontology demo's sign-in
 * page, widened to fill the whole screen).
 */
const NETWORK = (() => {
  const width = 1200;
  const height = 760;
  let seed = 11;
  const next = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const dots = Array.from({ length: 92 }, () => [next() * width, next() * height, 1.2 + next() * 2.6] as const);
  const lines: [number, number, number, number][] = [];
  dots.forEach((a, i) =>
    dots.forEach((b, j) => {
      if (j > i && Math.hypot(a[0] - b[0], a[1] - b[1]) < 120) lines.push([a[0], a[1], b[0], b[1]]);
    }),
  );
  return { width, height, dots, lines };
})();

function Network() {
  return (
    <svg className="login__network" viewBox={`0 0 ${NETWORK.width} ${NETWORK.height}`} preserveAspectRatio="xMidYMid slice"
      aria-hidden="true">
      {NETWORK.lines.map(([x1, y1, x2, y2], i) => (
        <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} />
      ))}
      {NETWORK.dots.map(([cx, cy, r], i) => (
        <circle key={i} cx={cx} cy={cy} r={r} />
      ))}
    </svg>
  );
}

interface Props {
  /** Shown above the form, e.g. why the previous session ended. */
  notice?: string | null;
  onSuccess: (session: LoginResponse) => void;
}

export function LoginPage({ notice, onSuccess }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0); // each Sign in click: its warning shows even if it was closed before
  const [showNotice, setShowNotice] = useState(true); // the notice goes once closed or once they try to sign in

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setAttempt((n) => n + 1);
    setShowNotice(false);
    if (!username.trim() || !password) {
      setError("Enter your LAN ID and password.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      onSuccess(await login({ username, password }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
      setPassword("");
      setSubmitting(false);
    }
  }

  const message = error ?? (showNotice ? notice : null);

  return (
    <main className="login">
      <Network />
      <div className="card">
        <header className="card__header">
          <OcbcLogo />
          <h1 className="card__title">Enterprise Data & Knowledge Portal</h1>
        </header>

        <form onSubmit={handleSubmit} noValidate>
          <Alert tone={error ? "error" : "info"} attempt={attempt} onClose={() => { setError(null); setShowNotice(false); }}>{message}</Alert>

          <div className="field">
            <label className="field__label" htmlFor="username">
              LAN ID
            </label>
            <input
              id="username"
              className="input"
              autoComplete="username"
              placeholder="Enter your LAN ID"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              autoFocus
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="password">
              Password
            </label>
            <input
              id="password"
              className="input"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          <button type="submit" className="btn" disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
