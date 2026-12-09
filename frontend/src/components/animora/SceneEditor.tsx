"use client";

import { useState } from "react";
import type { SceneContent, TemplateData } from "@/features/video-templates/types";
import { ErrorNote, FieldLabel, Spinner } from "./ui";

type Field = { name: string; kind: "text" | "icon" | "choice"; maxChars?: number | null; options?: string[] };

const ICON_PREFIX = "components/icons/";
const iconName = (v: string) => (v.startsWith(ICON_PREFIX) ? v.slice(ICON_PREFIX.length).replace(/\.svg$/, "") : v);

/** The editable slots of a scene type, read from the template's layers. */
function fieldsOf(template: TemplateData, type: string): Field[] {
  const out: Field[] = [];
  for (const l of template.scenes[type]?.layers ?? []) {
    if (l.kind === "flow" && l.slot) {
      for (let i = 1; i <= (l.maxNodes ?? 4); i++) {
        out.push({ name: `${l.slot}${i}`, kind: "text", maxChars: l.maxChars }, { name: `${l.slot}${i}Icon`, kind: "icon" });
      }
    } else if (l.kind === "image" && l.slot) {
      out.push(l.choices ? { name: l.slot, kind: "choice", options: Object.keys(l.choices) } : { name: l.slot, kind: "icon" });
    } else if (l.kind === "text" && l.slot) {
      out.push({ name: l.slot, kind: "text", maxChars: l.maxChars });
      if (l.highlight) out.push({ name: l.highlight.slot, kind: "text", maxChars: l.highlight.maxChars });
    }
  }
  return out;
}

/**
 * One scene's narration and on-screen text. Saving makes a new script version; the next render voices
 * only this scene again (the others come from the voice cache).
 */
export function SceneEditor({
  template,
  scene,
  onSave,
  onCancel,
}: {
  template: TemplateData;
  scene: SceneContent;
  onSave: (body: { narration: string; slots: Record<string, string> }) => Promise<void>;
  onCancel: () => void;
}) {
  const fields = fieldsOf(template, scene.type);
  const [narration, setNarration] = useState(scene.narration);
  const [slots, setSlots] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.name, f.kind === "icon" ? iconName(scene.slots[f.name] ?? "") : scene.slots[f.name] ?? ""])),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      // Empty slots are left out, so optional ones stay empty and required ones are reported by the backend.
      await onSave({ narration, slots: Object.fromEntries(Object.entries(slots).filter(([, v]) => v.trim())) });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save the scene.");
      setBusy(false);
    }
  }

  const input = "h-11 w-full rounded-xl border border-line-strong bg-paper px-3 text-sm text-ink focus:outline-2 focus:outline-offset-1 focus:outline-brand";

  return (
    <div className="flex flex-col gap-4">
      <label className="flex flex-col gap-1.5">
        <FieldLabel>Narration (spoken exactly as written)</FieldLabel>
        <textarea value={narration} onChange={(e) => setNarration(e.target.value)}
          className="min-h-28 w-full resize-y rounded-xl border border-line-strong bg-paper p-3 text-base leading-[1.6] text-ink focus:outline-2 focus:outline-offset-1 focus:outline-brand" />
      </label>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(220px,100%),1fr))] gap-3">
        {fields.map((f) => (
          <label key={f.name} className="flex flex-col gap-1.5">
            <FieldLabel>
              {f.name}
              {f.kind === "icon" ? " (icon name)" : f.maxChars ? ` · ${slots[f.name]?.length ?? 0}/${f.maxChars}` : ""}
            </FieldLabel>
            {f.kind === "choice" ? (
              <select value={slots[f.name]} onChange={(e) => setSlots({ ...slots, [f.name]: e.target.value })} className={input}>
                {f.options!.map((o) => <option key={o}>{o}</option>)}
              </select>
            ) : (
              <input value={slots[f.name]} onChange={(e) => setSlots({ ...slots, [f.name]: e.target.value })}
                aria-invalid={!!f.maxChars && (slots[f.name]?.length ?? 0) > f.maxChars} className={`${input} aria-invalid:border-brand`} />
            )}
          </label>
        ))}
      </div>
      {error && <ErrorNote><span className="whitespace-pre-line">{error}</span></ErrorNote>}
      <div className="flex gap-2.5">
        <button type="button" onClick={save} disabled={busy}
          className="flex h-11 cursor-pointer items-center gap-2 rounded-full bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-dark disabled:opacity-60">
          {busy && <Spinner size={16} className="border-on-brand/30 border-t-on-brand" />} Save scene
        </button>
        <button type="button" onClick={onCancel} disabled={busy}
          className="h-11 cursor-pointer rounded-full border-[1.5px] border-brand px-5 text-sm font-semibold text-brand hover:bg-blush">
          Cancel
        </button>
      </div>
    </div>
  );
}
