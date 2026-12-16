"use client";

import Link from "next/link";
import { AppShell } from "@/components/AppShell";

export function ModulePlaceholder({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <AppShell>
      {() => (
        <section
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "32px",
            display: "grid",
            gap: "16px",
          }}
        >
          <span
            style={{
              width: "fit-content",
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
            Acme Technologies Workspace
          </span>
          <h1
            style={{
              fontSize: "26px",
              fontWeight: 400,
              lineHeight: 1.25,
              letterSpacing: "-0.325px",
              color: "var(--color-ink)",
            }}
          >
            {title}
          </h1>
          <p style={{ color: "var(--color-body)", fontSize: "16px", maxWidth: "600px" }}>
            {description}
          </p>
          <div>
            <Link
              href="/dashboard"
              style={{
                display: "inline-flex",
                alignItems: "center",
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "9px 17px",
                height: "40px",
                fontSize: "14px",
                fontWeight: 500,
              }}
            >
              Back to Dashboard
            </Link>
          </div>
        </section>
      )}
    </AppShell>
  );
}
