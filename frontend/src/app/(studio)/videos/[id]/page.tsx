import { Suspense } from "react";
import { Studio } from "@/components/animora/Studio";

export const metadata = { title: "Studio · Animora" };

// Studio reads ?generate=1 with useSearchParams, which needs a Suspense boundary.
export default function StudioPage() {
  return (
    <Suspense>
      <Studio />
    </Suspense>
  );
}
