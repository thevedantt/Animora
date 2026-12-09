// Full-page messages: page not found, something broke, and the route loading state.

import Link from "next/link";
import type { ReactNode } from "react";
import { Spinner } from "./ui";

const button =
  "flex h-12 cursor-pointer items-center rounded-full px-6 text-sm font-semibold no-underline transition-colors";

export function StatusPage({ word, title, children, actions }: {
  word: string;
  title: string;
  children: ReactNode;
  actions: ReactNode;
}) {
  return (
    <main className="flex w-full flex-1 flex-col items-start justify-center gap-4 px-6 py-16 sm:px-10 xl:px-16">
      <span className="font-medium italic text-[34px] leading-none text-brand">{word}</span>
      <h1 className="m-0 max-w-3xl font-extrabold tracking-tight text-[52px] leading-[0.95] text-brand uppercase max-sm:text-4xl">
        {title}
      </h1>
      <p className="m-0 max-w-xl text-base text-muted">{children}</p>
      <div className="mt-3 flex flex-wrap gap-3">{actions}</div>
    </main>
  );
}

export function PrimaryLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className={`${button} bg-brand text-on-brand hover:bg-brand-dark`}>{children}</Link>;
}

export function SecondaryLink({ href, children }: { href: string; children: ReactNode }) {
  return <Link href={href} className={`${button} border-[1.5px] border-brand text-brand hover:bg-blush`}>{children}</Link>;
}

export function PrimaryButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className={`${button} bg-brand text-on-brand hover:bg-brand-dark`}>
      {children}
    </button>
  );
}

export function NotFoundView() {
  return (
    <StatusPage word="Oops" title="Nothing here"
      actions={<><PrimaryLink href="/videos">My videos</PrimaryLink><SecondaryLink href="/new">New video</SecondaryLink></>}>
      This page or video doesn&apos;t exist. It may have been deleted, or the link is wrong.
    </StatusPage>
  );
}

export function ErrorView({ retry }: { retry: () => void }) {
  return (
    <StatusPage word="Sorry" title="Something went wrong"
      actions={<><PrimaryButton onClick={retry}>Try again</PrimaryButton><SecondaryLink href="/videos">My videos</SecondaryLink></>}>
      This page hit an unexpected problem. Your videos are safe. Try again, and if it keeps happening, reload the page.
    </StatusPage>
  );
}

export function LoadingView() {
  return (
    <main className="flex flex-1 items-center justify-center gap-3 py-24 text-sm text-muted" aria-live="polite">
      <Spinner /> Loading…
    </main>
  );
}
