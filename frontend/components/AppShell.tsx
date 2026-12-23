"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { ApiError, fetchCurrentUser, logoutUser, UserIdentity } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/chat", label: "Orbit Chat" },
  { href: "/approvals", label: "Approvals" },
  { href: "/knowledge", label: "Knowledge Base" },
  { href: "/email", label: "Email" },
  { href: "/tasks", label: "Task Management" },
  { href: "/tickets", label: "IT Service Desk" },
  { href: "/directory", label: "Employee Directory" },
];

export function AppShell({
  children,
}: {
  children: (user: UserIdentity) => ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<UserIdentity | null>(null);
  const [loading, setLoading] = useState(true);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then((identity) => {
        if (active) {
          setUser(identity);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          if (err.code === "ACCOUNT_PENDING") {
            router.replace("/pending");
            return;
          }
          if (err.code === "ACCOUNT_DEACTIVATED") {
            router.replace("/login?deactivated=1");
            return;
          }
        }
        router.replace("/login");
      });

    return () => {
      active = false;
    };
  }, [router]);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logoutUser();
    } finally {
      router.replace("/login");
    }
  }

  if (loading || !user) {
    return (
      <div
        style={{
          minHeight: "100vh",
          backgroundColor: "var(--color-canvas)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--color-muted)",
          fontSize: "14px",
        }}
      >
        Loading Acme Technologies workspace...
      </div>
    );
  }

  return (
    <div style={{ minHeight: "100vh", backgroundColor: "var(--color-canvas)" }}>
      <header
        style={{
          height: "64px",
          borderBottom: "1px solid var(--color-hairline)",
          backgroundColor: "var(--color-canvas)",
        }}
      >
        <div
          style={{
            maxWidth: "1200px",
            height: "100%",
            margin: "0 auto",
            padding: "0 24px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "16px",
          }}
        >
          <Link href="/dashboard" style={{ display: "flex", alignItems: "center", gap: "10px" }}>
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
          </Link>

          <div style={{ display: "flex", alignItems: "center", gap: "16px" }}>
            <div style={{ textAlign: "right", lineHeight: 1.3 }}>
              <div style={{ fontSize: "14px", fontWeight: 500, color: "var(--color-ink)" }}>
                {user.full_name}
              </div>
              <div className="mono" style={{ fontSize: "12px", color: "var(--color-muted)" }}>
                {user.roles.join(", ") || "Member"}
                {user.department ? ` · ${user.department.name}` : ""}
              </div>
            </div>
            <ThemeToggle />
            <button
              type="button"
              onClick={handleSignOut}
              disabled={signingOut}
              style={{
                backgroundColor: "var(--color-surface-card)",
                color: "var(--color-ink)",
                border: "1px solid var(--color-hairline-strong)",
                borderRadius: "var(--rounded-md)",
                padding: "9px 16px",
                height: "40px",
                fontSize: "14px",
                fontWeight: 500,
                cursor: signingOut ? "not-allowed" : "pointer",
              }}
            >
              {signingOut ? "Signing out..." : "Sign out"}
            </button>
          </div>
        </div>
      </header>

      <div
        style={{
          maxWidth: "1200px",
          margin: "0 auto",
          padding: "32px 24px 80px",
          display: "grid",
          gridTemplateColumns: "220px minmax(0, 1fr)",
          gap: "32px",
          alignItems: "start",
        }}
      >
        <nav
          aria-label="Workspace navigation"
          style={{
            backgroundColor: "var(--color-surface-card)",
            border: "1px solid var(--color-hairline)",
            borderRadius: "var(--rounded-lg)",
            padding: "12px",
            display: "grid",
            gap: "4px",
          }}
        >
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                style={{
                  padding: "10px 12px",
                  borderRadius: "var(--rounded-sm)",
                  fontSize: "14px",
                  fontWeight: active ? 600 : 500,
                  color: active ? "var(--color-ink)" : "var(--color-body)",
                  backgroundColor: active ? "var(--color-canvas)" : "transparent",
                }}
              >
                {item.label}
              </Link>
            );
          })}
          {user.permissions.includes("admin.user:read:all") && (
            <>
              <div
                style={{
                  height: "1px",
                  backgroundColor: "var(--color-hairline-soft)",
                  margin: "6px 4px",
                }}
              />
              <Link
                href="/admin/users"
                style={{
                  padding: "10px 12px",
                  borderRadius: "var(--rounded-sm)",
                  fontSize: "14px",
                  fontWeight: pathname.startsWith("/admin") ? 600 : 500,
                  color: pathname.startsWith("/admin") ? "var(--color-ink)" : "var(--color-body)",
                  backgroundColor: pathname.startsWith("/admin")
                    ? "var(--color-canvas)"
                    : "transparent",
                }}
              >
                Account Management
              </Link>
            </>
          )}
        </nav>

        <main style={{ display: "grid", gap: "24px" }}>{children(user)}</main>
      </div>
    </div>
  );
}
