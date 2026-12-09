import { Suspense } from "react";
import { SiteHeader } from "@/components/animora/SiteHeader";
import { NotFoundView } from "@/components/animora/StatusPage";

export const metadata = { title: "Not found · Animora" };

// Unknown URLs. Outside the studio layout, so it brings its own header.
export default function NotFound() {
  return (
    <div className="animora-root flex min-h-screen flex-col bg-paper font-body text-ink">
      <Suspense>
        <SiteHeader />
      </Suspense>
      <NotFoundView />
    </div>
  );
}
