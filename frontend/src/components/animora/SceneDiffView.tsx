"use client";

import type { SceneDiff } from "@/lib/animora-api";

/** Words of `after` that are not in `before` are marked. Enough to see what the chat changed. */
function Marked({ before, after }: { before: string; after: string }) {
  const old = new Set(before.toLowerCase().split(/\s+/));
  return (
    <>
      {after.split(/(\s+)/).map((w, i) =>
        w.trim() && !old.has(w.toLowerCase()) ? (
          <mark key={i} className="rounded bg-blush px-0.5 text-brand-dark">{w}</mark>
        ) : (
          <span key={i}>{w}</span>
        ),
      )}
    </>
  );
}

/** Before and after of one scene the last chat message changed: narration, then each changed slot. */
export function SceneDiffView({ diff }: { diff: SceneDiff }) {
  const { before, after } = diff;
  if (!after) return null;
  if (!before) {
    return (
      <p className="m-0 text-base leading-[1.65] text-ink-soft">
        <span className="mr-2 rounded-full bg-brand px-2.5 py-1 text-[11px] font-bold text-on-brand">New scene</span>
        {after.narration}
      </p>
    );
  }
  const slots = Object.keys({ ...before.slots, ...after.slots }).filter((k) => before.slots[k] !== after.slots[k]);
  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 text-base leading-[1.65] text-ink-soft">
        <Marked before={before.narration} after={after.narration} />
      </p>
      {before.narration !== after.narration && (
        <p className="m-0 text-sm text-muted line-through decoration-brand/40">{before.narration}</p>
      )}
      {before.type !== after.type && (
        <p className="m-0 text-sm text-muted">Layout: {before.type} → {after.type}</p>
      )}
      {slots.length > 0 && (
        <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
          {slots.map((k) => (
            <div key={k} className="contents">
              <dt className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">{k}</dt>
              <dd className="m-0 text-ink">
                {after.slots[k] ? <Marked before={before.slots[k] ?? ""} after={after.slots[k]} /> : <em className="text-muted">removed</em>}
                {before.slots[k] && <span className="ml-2 text-muted line-through decoration-brand/40">{before.slots[k]}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
