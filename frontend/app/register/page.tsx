"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ApiError, registerUser } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await registerUser({
        full_name: fullName,
        email,
        password,
      });
      router.replace(`/pending?registered=1&email=${encodeURIComponent(user.email)}`);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to submit registration. Please try again.");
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
            Request an Orbit account
          </h1>
          <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
            New accounts enter pending review until an administrator activates access.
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
            Full name
            <input
              type="text"
              required
              autoComplete="name"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Alex Rivera"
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
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 8 characters"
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
            {submitting ? "Submitting..." : "Submit registration"}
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
          <span>Already have an account?</span>
          <Link href="/login" style={{ color: "var(--color-ink)", fontWeight: 500 }}>
            Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
