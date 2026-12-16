"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { BusinessOverview, fetchBusinessOverview } from "@/lib/api";

export default function DashboardPage() {
  const [overview, setOverview] = useState<BusinessOverview | null>(null);

  useEffect(() => {
    let active = true;
    fetchBusinessOverview()
      .then((data) => {
        if (active) setOverview(data);
      })
      .catch(() => {
        // AppShell handles auth redirects if session is invalid
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <AppShell>
      {(user) => (
        <>
          <section
            style={{
              backgroundColor: "var(--color-surface-card)",
              border: "1px solid var(--color-hairline)",
              borderRadius: "var(--rounded-lg)",
              padding: "24px",
              display: "grid",
              gap: "12px",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
              <h1
                style={{
                  fontSize: "26px",
                  fontWeight: 400,
                  lineHeight: 1.25,
                  letterSpacing: "-0.325px",
                  color: "var(--color-ink)",
                }}
              >
                Welcome back, {user.full_name}
              </h1>
              <span
                className="mono"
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
                {user.status}
              </span>
            </div>
            <p style={{ fontSize: "15px", color: "var(--color-body)" }}>
              Signed in as <span className="mono">{user.email}</span>
              {user.roles.length > 0 ? ` · Role: ${user.roles.join(", ")}` : ""}
              {user.department ? ` · Department: ${user.department.name}` : ""}
            </p>
          </section>

          <section
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
              gap: "16px",
            }}
          >
            {(overview?.modules ?? []).map((mod) => (
              <Link
                key={mod.key}
                href={mod.href}
                style={{
                  backgroundColor: "var(--color-surface-card)",
                  border: "1px solid var(--color-hairline)",
                  borderRadius: "var(--rounded-lg)",
                  padding: "24px",
                  display: "grid",
                  gap: "10px",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
                  <h2 style={{ fontSize: "18px", fontWeight: 600, color: "var(--color-ink)" }}>
                    {mod.name}
                  </h2>
                  <span
                    className="mono"
                    style={{
                      fontSize: "11px",
                      color: "var(--color-muted)",
                      backgroundColor: "var(--color-canvas-soft)",
                      border: "1px solid var(--color-hairline)",
                      padding: "2px 8px",
                      borderRadius: "var(--rounded-pill)",
                    }}
                  >
                    {mod.status}
                  </span>
                </div>
                <p style={{ fontSize: "14px", color: "var(--color-body)" }}>
                  {mod.description}
                </p>
              </Link>
            ))}
          </section>
        </>
      )}
    </AppShell>
  );
}
