"use client";

import {
  Show,
  SignInButton,
  SignUpButton,
  useClerk,
  useUser,
} from "@clerk/nextjs";
import Link from "next/link";
import { usePathname } from "next/navigation";

export function SiteHeader() {
  const pathname = usePathname();
  const onVideos = pathname === "/videos";
  const onAniAi = pathname?.startsWith("/ani-ai");
  const onLibrary = pathname === "/library";

  return (
    <header className="border-b border-line bg-header">
      <nav className="flex w-full px-6 sm:px-10 xl:px-16 flex-wrap items-center justify-between gap-4 py-4">
        <Link
          href="/new"
          className="flex items-center gap-2.5 text-ink no-underline"
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- the app icon, already sized */}
          <img src="/icon.png" alt="" width={34} height={34} className="size-[34px]" />
          <span className="text-[17px] font-bold tracking-[-0.01em] max-sm:hidden">
            Animora
          </span>
        </Link>

        <div className="flex items-center gap-2 sm:gap-5">
          <Show when="signed-out">
            <SignInButton>
              <button
                type="button"
                className="rounded-full px-4 py-2.5 text-sm font-semibold text-ink no-underline transition-colors hover:text-brand"
              >
                Sign in
              </button>
            </SignInButton>
            <SignUpButton>
              <button
                type="button"
                className="rounded-full bg-brand px-[18px] py-2.5 text-sm font-semibold text-on-brand transition-colors hover:bg-brand-dark"
              >
                Sign up
              </button>
            </SignUpButton>
          </Show>
          <Show when="signed-in">
            <Link
              href="/videos"
              aria-current={onVideos ? "page" : undefined}
              className={`text-sm no-underline transition-colors hover:text-brand ${
                onVideos
                  ? "font-semibold text-brand"
                  : "font-medium text-muted-strong"
              }`}
            >
              My videos
            </Link>
            <Link
              href="/library"
              aria-current={onLibrary ? "page" : undefined}
              className={`text-sm no-underline transition-colors hover:text-brand max-sm:hidden ${
                onLibrary ? "font-semibold text-brand" : "font-medium text-muted-strong"
              }`}
            >
              Library
            </Link>
            <Link
              href="/ani-ai"
              aria-current={onAniAi ? "page" : undefined}
              className={`flex items-center gap-1.5 rounded-full border-[1.5px] px-3 py-2 text-sm no-underline transition-colors sm:px-4 ${
                onAniAi ? "border-brand bg-blush-pale font-semibold text-brand" : "border-line-strong font-medium text-muted-strong hover:border-brand hover:text-brand"
              }`}
            >
              <span aria-hidden="true" className="flex size-5 items-center justify-center rounded-md bg-brand text-[9px] font-extrabold text-on-brand max-sm:hidden">AI</span>
              Ani-AI
            </Link>
            <Link
              href="/new"
              className="flex items-center rounded-full bg-brand px-3 py-2.5 text-sm font-semibold text-on-brand no-underline transition-colors hover:bg-brand-dark sm:px-[18px]"
            >
              <span className="max-sm:hidden">New video</span>
              <span className="sm:hidden">+ New</span>
            </Link>
            <AccountButton />
          </Show>
        </div>
      </nav>
    </header>
  );
}

function AccountButton() {
  const { user } = useUser();
  const { openUserProfile } = useClerk();
  const name = user?.fullName || user?.primaryEmailAddress?.emailAddress || "";
  const initials =
    name
      .split(/[\s@._-]+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase())
      .join("") || "?";

  return (
    <button
      type="button"
      aria-label="Account"
      onClick={() => openUserProfile()}
      className="size-10 cursor-pointer rounded-full border-2 border-line bg-blush text-sm font-bold text-brand-dark"
    >
      {initials}
    </button>
  );
}
