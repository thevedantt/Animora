import { ClerkProvider } from "@clerk/nextjs";
import type { Metadata } from "next";
import { Poppins } from "next/font/google";
import "./globals.css";

const poppins = Poppins({
  variable: "--font-poppins",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
});

export const metadata: Metadata = {
  title: "Animora",
  description: "AI explainer video generation",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <ClerkProvider>
      <html
        lang="en"
        className={`${poppins.variable} h-full antialiased`}
      >
        <body className="flex min-h-full flex-col bg-paper font-body text-ink">{children}</body>
      </html>
    </ClerkProvider>
  );
}
