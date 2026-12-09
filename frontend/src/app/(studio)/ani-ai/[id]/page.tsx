import { Suspense } from "react";
import { AniAi } from "@/components/animora/AniAi";

export const metadata = { title: "Ani-AI · Animora" };

// AniAi reads the id with useParams, so the page itself touches no runtime data.
export default function AniAiChatPage() {
  return (
    <Suspense>
      <AniAi />
    </Suspense>
  );
}
