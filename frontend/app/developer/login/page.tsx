"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ApiError, loginDeveloper } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

export default function DeveloperLoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginDeveloper({ username_or_email: identifier, password });
      router.replace("/developer");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to authenticate Developer session right now.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        backgroundColor: "var(--color-canvas)",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: "24px",
      }}
    >
      <div
        style={{
          width: "100%",
          maxWidth: "420px",
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "32px",
          display: "grid",
          gap: "24px",
        }}
      >
        <div style={{ display: "grid", gap: "8px" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <span
                style={{
                  width: "10px",
                  height: "10px",
                  borderRadius: "var(--rounded-pill)",
                  backgroundColor: "var(--color-primary)",
                  display: "inline-block",
                }}
              />
              <span style={{ fontSize: "16px", fontWeight: 600 }}>Orbit</span>
              <span
                style={{
                  fontSize: "11px",
                  fontWeight: 600,
                  letterSpacing: "0.88px",
                  textTransform: "uppercase",
                  backgroundColor: "var(--color-ink)",
                  color: "var(--color-canvas)",
                  padding: "4px 10px",
                  borderRadius: "var(--rounded-pill)",
                }}
              >
                Developer Console
              </span>
            </div>
            <ThemeToggle />
          </div>
          <h1
            style={{
              fontSize: "26px",
              fontWeight: 400,
              lineHeight: 1.25,
              letterSpacing: "-0.325px",
              color: "var(--color-ink)",
              marginTop: "8px",
            }}
          >
            Developer control plane
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
            Sign in with an isolated Developer account to inspect service health, durable audit
            events, and tester account status.
          </p>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              backgroundColor: "var(--color-canvas-soft)",
              border: "1px solid var(--color-semantic-error)",
              borderRadius: "var(--rounded-md)",
              padding: "12px 14px",
              fontSize: "14px",
              color: "var(--color-semantic-error)",
            }}
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: "grid", gap: "16px" }}>
          <label style={{ display: "grid", gap: "6px", fontSize: "14px", fontWeight: 500 }}>
            Username or email
            <input
              type="text"
              required
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="orbit-dev"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "12px 16px",
                height: "44px",
                fontSize: "15px",
              }}
            />
          </label>

          <label style={{ display: "grid", gap: "6px", fontSize: "14px", fontWeight: 500 }}>
            Password
            <input
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "12px 16px",
                height: "44px",
                fontSize: "15px",
              }}
            />
          </label>

          <button
            type="submit"
            disabled={submitting}
            style={{
              backgroundColor: "var(--color-primary)",
              color: "var(--color-on-primary)",
              border: "none",
              borderRadius: "var(--rounded-md)",
              height: "40px",
              padding: "10px 18px",
              fontSize: "14px",
              fontWeight: 500,
              cursor: submitting ? "not-allowed" : "pointer",
              opacity: submitting ? 0.75 : 1,
              marginTop: "4px",
            }}
          >
            {submitting ? "Signing in..." : "Sign in to Console"}
          </button>
        </form>
      </div>
    </div>
  );
}
