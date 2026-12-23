"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { ApiError, loginUser } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const deactivatedNotice = searchParams.get("deactivated") === "1";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(
    deactivatedNotice
      ? "Your account has been deactivated. Please contact an administrator."
      : null
  );
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginUser({ email, password });
      router.replace("/dashboard");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.code === "ACCOUNT_PENDING") {
          router.replace(`/pending?email=${encodeURIComponent(email)}`);
          return;
        }
        setError(err.message);
      } else {
        setError("Unable to sign in right now. Please try again.");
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
                  backgroundColor: "var(--color-surface-strong)",
                  color: "var(--color-ink)",
                  padding: "4px 10px",
                  borderRadius: "var(--rounded-pill)",
                }}
              >
                Acme Technologies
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
            Sign in to Orbit
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
            Access Acme Technologies internal operations and team workflows.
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
            Work email
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@acme.test"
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
              placeholder="Enter your password"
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
              padding: "10px 18px",
              height: "40px",
              fontSize: "14px",
              fontWeight: 500,
              cursor: submitting ? "not-allowed" : "pointer",
              marginTop: "4px",
            }}
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div
          style={{
            borderTop: "1px solid var(--color-hairline)",
            paddingTop: "16px",
            fontSize: "14px",
            color: "var(--color-body)",
            display: "flex",
            justifyContent: "space-between",
          }}
        >
          <span>New to Acme Technologies?</span>
          <Link href="/register" style={{ color: "var(--color-ink)", fontWeight: 500 }}>
            Request an account
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}
