"use client";

import { useEffect } from "react";
import { ErrorView } from "@/components/animora/StatusPage";

// A crash while drawing a studio page. The header stays, so the user can still get around.
export default function StudioError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => console.error(error), [error]);
  return <ErrorView retry={reset} />;
}
