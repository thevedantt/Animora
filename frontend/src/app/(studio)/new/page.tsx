import { Suspense } from "react";
import { NewVideo } from "@/components/animora/NewVideo";

export const metadata = { title: "New video · Animora" };

// NewVideo reads ?topic= with useSearchParams, which needs a Suspense boundary.
export default function NewVideoPage() {
  return (
    <Suspense>
      <NewVideo />
    </Suspense>
  );
}
