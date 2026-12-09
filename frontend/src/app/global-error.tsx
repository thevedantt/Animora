"use client";

import "./globals.css";
import { ErrorView } from "@/components/animora/StatusPage";

// The root layout itself failed (e.g. sign-in could not load). Replaces it, so it has its own html and body.
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body className="animora-root flex min-h-screen flex-col bg-paper font-body text-ink">
        <ErrorView retry={reset} />
      </body>
    </html>
  );
}
