"use client";

import { useEffect, useState } from "react";
import { languageCode, useAnimoraApi } from "@/lib/animora-api";
import { ErrorNote, FieldLabel, Spinner } from "./ui";

// Must match backend app/services/narration.py VOICE_CHOICES.
const VOICES = [
  { id: "", label: "Classic", note: "The original voice" },
  { id: "Achird", label: "Achird", note: "Friendly, male" },
  { id: "Sulafat", label: "Sulafat", note: "Warm, female" },
  { id: "Puck", label: "Puck", note: "Upbeat, male" },
  { id: "Aoede", label: "Aoede", note: "Breezy, female" },
  { id: "Charon", label: "Charon", note: "Clear, male" },
  { id: "Kore", label: "Kore", note: "Confident, female" },
];

// Voices offered per language (display label). "" is that language's classic voice; for Hinglish the classic
// voice is Kore, so it isn't listed twice. Edit here to change who appears; anything missing falls back to all.
const BY_LANGUAGE: Record<string, string[]> = {
  English: ["", "Achird", "Sulafat", "Puck", "Aoede", "Charon", "Kore"],
  Hindi: ["", "Charon", "Kore"],
  Hinglish: ["Kore", "Puck"],
  Marathi: ["", "Achird", "Sulafat"],
};

/** New video page: pick the narrator. ▶ plays a short line in the chosen language. */
export function VoicePicker({ value, language, onChange }: {
  value: string;
  language: string; // display label, e.g. "Hinglish"
  onChange: (voice: string) => void;
}) {
  const api = useAnimoraApi();
  const [playing, setPlaying] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ids = BY_LANGUAGE[language];
  const voices = ids ? VOICES.filter((v) => ids.includes(v.id)) : VOICES;
  // Switching language drops a voice that language doesn't offer.
  useEffect(() => {
    if (!voices.some((v) => v.id === value)) onChange(voices[0].id);
  }, [language]); // eslint-disable-line react-hooks/exhaustive-deps

  async function play(voice: string) {
    setPlaying(voice);
    setError(null);
    try {
      const url = await api.previewVoice(voice, languageCode(language));
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't play the voice.");
    } finally {
      setPlaying(null);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <FieldLabel>Voice · {language}</FieldLabel>
      <div role="radiogroup" aria-label="Voice" className="grid grid-cols-2 gap-2">
        {voices.map((v) => {
          const on = v.id === value;
          return (
            <div key={v.id || "classic"}
              className={`flex items-center gap-2 rounded-2xl border-[1.5px] px-2.5 py-2 transition-colors ${on ? "border-brand bg-blush-pale" : "border-line-strong bg-paper hover:border-brand"}`}>
              <button type="button" onClick={() => play(v.id)} disabled={playing !== null} aria-label={`Play ${v.label}`}
                className="flex size-8 flex-none cursor-pointer items-center justify-center rounded-full bg-brand text-xs text-on-brand disabled:cursor-wait disabled:opacity-60">
                {playing === v.id ? <Spinner size={12} className="border-on-brand/30 border-t-on-brand" /> : "▶"}
              </button>
              <button type="button" role="radio" aria-checked={on} onClick={() => onChange(v.id)}
                className="flex min-w-0 flex-1 cursor-pointer flex-col items-start text-left">
                <span className="text-sm font-semibold text-ink">{v.label}</span>
                <span className="truncate text-xs text-muted">{on ? "Selected" : v.note}</span>
              </button>
            </div>
          );
        })}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
    </div>
  );
}
