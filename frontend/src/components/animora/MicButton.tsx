"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

// The Web Speech API is not in TypeScript's DOM types yet; only what this file uses.
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};
type RecognitionClass = new () => Recognition;

const recognitionClass = (): RecognitionClass | undefined =>
  typeof window === "undefined"
    ? undefined
    : ((window as unknown as { SpeechRecognition?: RecognitionClass; webkitSpeechRecognition?: RecognitionClass })
        .SpeechRecognition ??
      (window as unknown as { webkitSpeechRecognition?: RecognitionClass }).webkitSpeechRecognition);

const noop = () => () => {};

/** Speech code for the language labels and codes the app uses. */
export const speechLang = (language?: string | null) =>
  ({ Hindi: "hi-IN", hi: "hi-IN", Marathi: "mr-IN", mr: "mr-IN" } as Record<string, string>)[language ?? ""] ?? "en-IN";

/**
 * Speak instead of typing: each finished phrase is handed to onText. Uses the browser's own speech recognition
 * (Chrome, Edge, Safari), so there is no cost; the button hides itself where the browser has none.
 */
export function MicButton({ lang, onText, disabled = false }: { lang: string; onText: (text: string) => void; disabled?: boolean }) {
  const supported = useSyncExternalStore(noop, () => !!recognitionClass(), () => false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Recognition | null>(null);
  const onTextRef = useRef(onText);
  useEffect(() => {
    onTextRef.current = onText;
  }, [onText]);
  useEffect(() => () => rec.current?.stop(), []);

  if (!supported) return null;

  function toggle() {
    if (listening) return rec.current?.stop();
    const Rec = recognitionClass();
    if (!Rec) return;
    const r = new Rec();
    r.lang = lang;
    r.interimResults = false;
    r.continuous = true;
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) onTextRef.current(e.results[i][0].transcript.trim());
      }
    };
    r.onerror = (e) => {
      setError(e.error === "not-allowed" ? "Allow the microphone to speak." : e.error === "no-speech" ? null : "Couldn't hear that.");
    };
    r.onend = () => setListening(false);
    rec.current = r;
    setError(null);
    setListening(true);
    r.start();
  }

  return (
    <span className="relative flex flex-none items-center">
      <button
        type="button"
        onClick={toggle}
        disabled={disabled}
        aria-pressed={listening}
        aria-label={listening ? "Stop listening" : "Speak"}
        title={error ?? (listening ? "Listening… click to stop" : "Speak")}
        className={`flex size-9 cursor-pointer items-center justify-center rounded-xl transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
          listening ? "animate-pulse bg-brand text-on-brand" : "text-muted hover:bg-chip hover:text-brand"
        }`}
      >
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
      </button>
      {error && <span role="status" className="absolute right-0 bottom-full mb-1 whitespace-nowrap rounded-md bg-ink px-2 py-1 text-[11px] text-paper">{error}</span>}
    </span>
  );
}
