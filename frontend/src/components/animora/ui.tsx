// Small shared pieces of the Animora design.

import type { ReactNode, SelectHTMLAttributes } from "react";

/** "Your IDEA" style heading: script word + condensed caps word. */
export function DuoHeading({
  script,
  title,
  as: Tag = "h2",
  size = "md",
}: {
  script: string;
  title: string;
  as?: "h1" | "h2";
  size?: "md" | "sm";
}) {
  return (
    <div className="flex items-baseline gap-2.5">
      <span className={`font-medium italic leading-none text-brand ${size === "md" ? "text-[30px]" : "text-[24px]"}`}>{script}</span>
      <Tag
        className={`m-0 font-extrabold tracking-tight uppercase text-brand ${
          size === "md" ? "text-[34px]" : "text-[24px]"
        }`}
      >
        {title}
      </Tag>
    </div>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-3xl border border-line bg-card p-6 xl:p-8 ${className}`}>{children}</div>;
}

export function FieldLabel({ children }: { children: ReactNode }) {
  return <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">{children}</span>;
}

export function SelectField({
  label,
  options,
  ...props
}: { label: string; options: readonly string[] } & SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <label className="flex flex-col gap-1.5">
      <FieldLabel>{label}</FieldLabel>
      <select
        {...props}
        className="h-11 rounded-xl border border-line-strong bg-paper px-3 text-sm font-medium text-ink focus:outline-2 focus:outline-offset-1 focus:outline-brand"
      >
        {options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    </label>
  );
}

export function Spinner({ size = 18, className = "" }: { size?: number; className?: string }) {
  return (
    <span
      aria-hidden="true"
      style={{ width: size, height: size }}
      className={`flex-none animate-spin-fast rounded-full border-[3px] border-blush border-t-brand ${className}`}
    />
  );
}

export function CheckIcon({ size = 18, className = "", strokeWidth = 2.5 }: { size?: number; className?: string; strokeWidth?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d="M5 12l5 5L20 7" />
    </svg>
  );
}

export function ArrowIcon({ dir = "right", size = 18 }: { dir?: "left" | "right"; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={dir === "right" ? "M5 12h14M13 6l6 6-6 6" : "M19 12H5M11 18l-6-6 6-6"} />
    </svg>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="m-0 rounded-xl border border-brand/30 bg-blush-pale px-4 py-3 text-sm text-brand-dark">
      {children}
    </p>
  );
}
