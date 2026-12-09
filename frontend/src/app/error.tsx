"use client";

import { useEffect } from "react";
import { ErrorView } from "@/components/animora/StatusPage";

// A crash outside the studio pages (including the studio header itself).
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => console.error(error), [error]);
  return (
    <div className="animora-root flex min-h-screen flex-col bg-paper font-body text-ink">
      <ErrorView retry={reset} />
    </div>
  );
}
