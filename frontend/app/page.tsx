"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ApiError, fetchCurrentUser } from "@/lib/api";

export default function HomePage() {
  const router = useRouter();

  useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then(() => {
        if (active) router.replace("/dashboard");
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.code === "ACCOUNT_PENDING") {
          router.replace("/pending");
          return;
        }
        router.replace("/login");
      });

    return () => {
      active = false;
    };
  }, [router]);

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
      Redirecting to Orbit...
    </div>
  );
}
