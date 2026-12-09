import type { Metadata } from "next";
import { Caveat, Noto_Sans_Devanagari } from "next/font/google";
import { LANDING_HTML } from "@/components/animora/landing-html";

const caveat = Caveat({ variable: "--font-caveat", subsets: ["latin"], weight: ["600", "700"] });
const deva = Noto_Sans_Devanagari({ variable: "--font-deva", subsets: ["devanagari"], weight: ["500", "700"] });

export const metadata: Metadata = {
  title: "Animora: explain anything visually",
  description: "Turn a topic, PDF, link or script into a narrated, animated explainer video.",
};

/** Public landing page. Static markup from the design; its buttons go to /new (sign-in first if needed). */
export default function Home() {
  return <div className={`${caveat.variable} ${deva.variable}`} dangerouslySetInnerHTML={{ __html: LANDING_HTML }} />;
}
