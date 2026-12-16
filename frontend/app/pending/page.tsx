"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

function PendingContent() {
  const searchParams = useSearchParams();
  const email = searchParams.get("email");
  const registered = searchParams.get("registered") === "1";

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
          maxWidth: "480px",
          backgroundColor: "var(--color-surface-card)",
          border: "1px solid var(--color-hairline)",
          borderRadius: "var(--rounded-lg)",
          padding: "32px",
          display: "grid",
          gap: "20px",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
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
          </div>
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
            Pending Approval
          </span>
        </div>

        <h1
          style={{
            fontSize: "26px",
            fontWeight: 400,
            lineHeight: 1.25,
            letterSpacing: "-0.325px",
            color: "var(--color-ink)",
          }}
        >
          {registered ? "Registration received" : "Account pending approval"}
        </h1>

        <p style={{ fontSize: "15px", color: "var(--color-body)", lineHeight: 1.6 }}>
          {email ? (
            <>
              The account <span className="mono">{email}</span> is currently in{" "}
              <span className="mono">PENDING</span> status.
            </>
          ) : (
            <>
              Your account is currently in <span className="mono">PENDING</span> status.
            </>
          )}{" "}
          An Acme Technologies Super Admin must approve your account and assign your
          business role before you can access Orbit Chat and company modules.
        </p>

        <div
          style={{
            borderTop: "1px solid var(--color-hairline)",
            paddingTop: "16px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <Link
            href="/login"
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
            Back to sign in
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function PendingPage() {
  return (
    <Suspense fallback={null}>
      <PendingContent />
    </Suspense>
  );
}
