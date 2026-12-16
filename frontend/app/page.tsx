"use client";

import { useEffect, useState } from "react";

interface ServiceCheck {
  status: string;
  detail?: string | null;
}

interface HealthPayload {
  status: string;
  app: string;
  organization: string;
  environment: string;
  timestamp: string;
  checks: Record<string, ServiceCheck>;
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function HomePage() {
  const [health, setHealth] = useState<HealthPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE_URL}/api/health`)
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        return (await res.json()) as HealthPayload;
      })
      .then((data) => {
        if (active) {
          setHealth(data);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Backend unreachable");
        }
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <div style={{ minHeight: "100vh", backgroundColor: "var(--color-canvas)" }}>
      <header
        style={{
          height: "64px",
          borderBottom: "1px solid var(--color-hairline)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 24px",
          maxWidth: "1200px",
          margin: "0 auto",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
          <span
            style={{
              width: "10px",
              height: "10px",
              borderRadius: "var(--rounded-pill)",
              backgroundColor: "var(--color-primary)",
              display: "inline-block",
            }}
          />
          <span style={{ fontSize: "16px", fontWeight: 600, letterSpacing: "-0.01em" }}>
            Orbit
          </span>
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

        <nav style={{ display: "flex", alignItems: "center", gap: "20px", fontSize: "14px", fontWeight: 500 }}>
          <span style={{ color: "var(--color-muted)" }}>Internal Assistant</span>
          <a
            href={`${API_BASE_URL}/docs`}
            target="_blank"
            rel="noreferrer"
            style={{
              backgroundColor: "var(--color-primary)",
              color: "var(--color-on-primary)",
              padding: "10px 18px",
              borderRadius: "var(--rounded-md)",
              fontSize: "14px",
              fontWeight: 500,
              lineHeight: 1,
            }}
          >
            API Docs
          </a>
        </nav>
      </header>

      <main
        style={{
          maxWidth: "1200px",
          margin: "0 auto",
          padding: "80px 24px",
          display: "grid",
          gap: "32px",
        }}
      >
        <section style={{ maxWidth: "720px", display: "grid", gap: "16px" }}>
          <h1
            style={{
              fontSize: "36px",
              fontWeight: 400,
              lineHeight: 1.2,
              letterSpacing: "-0.72px",
              color: "var(--color-ink)",
            }}
          >
            Acme Technologies internal operations assistant
          </h1>
          <p style={{ color: "var(--color-body)", fontSize: "16px" }}>
            Orbit connects company knowledge, email, tasks, IT service desk, and employee
            directory workflows in one local-first workspace.
          </p>
        </section>

        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "24px",
            display: "grid",
            gap: "16px",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ fontSize: "18px", fontWeight: 600 }}>System Status</h2>
            <span
              className="mono"
              style={{
                fontSize: "12px",
                padding: "4px 10px",
                borderRadius: "var(--rounded-pill)",
                backgroundColor: "var(--color-canvas-soft)",
                border: "1px solid var(--color-hairline)",
                color:
                  health?.status === "ok"
                    ? "var(--color-semantic-success)"
                    : error
                      ? "var(--color-semantic-error)"
                      : "var(--color-muted)",
              }}
            >
              {health ? health.status.toUpperCase() : error ? "UNREACHABLE" : "CHECKING"}
            </span>
          </div>

          {error ? (
            <p className="mono" style={{ fontSize: "13px", color: "var(--color-semantic-error)" }}>
              Could not reach backend at {API_BASE_URL}/api/health ({error})
            </p>
          ) : health ? (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                gap: "12px",
              }}
            >
              {Object.entries(health.checks).map(([name, check]) => (
                <div
                  key={name}
                  style={{
                    backgroundColor: "var(--color-canvas-soft)",
                    border: "1px solid var(--color-hairline)",
                    borderRadius: "var(--rounded-md)",
                    padding: "16px",
                    display: "grid",
                    gap: "6px",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ fontSize: "14px", fontWeight: 600, textTransform: "capitalize" }}>
                      {name}
                    </span>
                    <span
                      className="mono"
                      style={{
                        fontSize: "12px",
                        color:
                          check.status === "ok"
                            ? "var(--color-semantic-success)"
                            : "var(--color-muted)",
                      }}
                    >
                      {check.status}
                    </span>
                  </div>
                  <span className="mono" style={{ fontSize: "12px", color: "var(--color-body)" }}>
                    {check.detail ?? "—"}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="mono" style={{ fontSize: "13px", color: "var(--color-muted)" }}>
              Checking backend services...
            </p>
          )}
        </section>
      </main>
    </div>
  );
}
