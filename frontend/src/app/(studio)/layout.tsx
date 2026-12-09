import { Suspense, type ReactNode } from "react";
import { SiteHeader } from "@/components/animora/SiteHeader";

// Shared shell for /new, /videos and /videos/[id].
export default function StudioLayout({ children }: { children: ReactNode }) {
  return (
    <div className="animora-root flex min-h-screen flex-col bg-paper font-body text-ink">
      <Suspense>
        <SiteHeader />
      </Suspense>
      {children}
    </div>
  );
}
