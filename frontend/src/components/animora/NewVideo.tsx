"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { listTemplates, templateAssetUrl, type TemplateSummary } from "@/features/video-templates/api";
import { DEFAULT_TEMPLATE, useAnimoraApi } from "@/lib/animora-api";
import { MicButton, speechLang } from "./MicButton";
import { PasteScript } from "./PasteScript";
import { VoicePicker } from "./VoicePicker";
import { ArrowIcon, Card, DuoHeading, ErrorNote, FieldLabel, SelectField, Spinner } from "./ui";

const MAX = 2000;
const EXAMPLES = ["How does RAG work?", "Why is the sky blue?", "What is compound interest?"];
const LANGUAGES = ["English", "Hindi", "Hinglish", "Marathi"] as const;
const LENGTHS = ["60 seconds", "90 seconds", "3 minutes"] as const;
const AUDIENCES = ["Everyone", "Students", "Professionals"] as const;
const LEVELS = ["Beginner", "Intermediate", "Expert"] as const;
const WEB = ["Auto", "Always", "Off"] as const;

const STEPS = [
  { n: "01", title: "Write", body: "Gemini drafts a narrated script tuned to your audience and length." },
  { n: "02", title: "Storyboard", body: "The script is split into scenes, each with its own visual idea." },
  { n: "03", title: "Animate", body: "Every scene comes to life with motion, captions and voice." },
];

/** Short project title from the idea: first sentence, at most 80 characters. */
function titleFrom(idea: string) {
  const first = idea.trim().split(/(?<=[.?!])\s|\n/)[0].replace(/[?.!]+$/, "");
  return first.length > 80 ? `${first.slice(0, 77).trimEnd()}…` : first;
}

export function NewVideo() {
  const api = useAnimoraApi();
  const router = useRouter();
  const search = useSearchParams();
  const [idea, setIdea] = useState(() => (search.get("topic") ?? "").slice(0, MAX)); // from "What to make next"
  const [language, setLanguage] = useState<string>("English");
  const [length, setLength] = useState<string>("90 seconds");
  const [audience, setAudience] = useState<string>("Everyone");
  const [level, setLevel] = useState<string>("Beginner");
  const [templateId, setTemplateId] = useState<string>(DEFAULT_TEMPLATE);
  const [voice, setVoice] = useState("");
  const [soundEffects, setSoundEffects] = useState(true);
  const [webResearch, setWebResearch] = useState<string>("Auto");
  const [useLibrary, setUseLibrary] = useState(false);
  const [templates, setTemplates] = useState<TemplateSummary[] | null>(null);
  const [starting, setStarting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<"topic" | "document" | "script">("topic");
  const [docKind, setDocKind] = useState<"pdf" | "url">("pdf");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const style = templates?.find((t) => t.id === templateId)?.name;
  const fetchTemplates = () => listTemplates().then(setTemplates, () => setTemplates([]));
  const loadTemplates = () => {
    setTemplates(null); // spinner while retrying
    fetchTemplates();
  };
  useEffect(() => void fetchTemplates(), []);

  /** An empty project with these settings, opened in the Studio where the chat starts the script. */
  async function startInChat() {
    setStarting(true);
    setError(null);
    try {
      const project = await api.createProject({
        title: idea.trim() ? titleFrom(idea) : "Untitled video",
        topic: "",
        settings: { language, length, audience, level, animationStyle: style, templateId, voice, soundEffects, webResearch, useLibrary },
      });
      router.push(`/videos/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
      setStarting(false);
    }
  }

  /** A project whose research reads the PDF or page; the idea box becomes an optional focus. */
  async function startFromDocument() {
    if (docKind === "pdf" && !file) return setError("Choose a PDF first.");
    if (docKind === "url" && !url.trim()) return setError("Paste a link first.");
    if (file && file.size > 15 * 1024 * 1024) return setError("The PDF is larger than 15 MB.");
    setBusy(true);
    setError(null);
    let projectId: string | null = null;
    try {
      const project = await api.createProject({
        title: "Untitled video",
        topic: idea.trim(),
        sourceMode: "document",
        settings: { language, length, audience, level, animationStyle: style, templateId, voice, soundEffects, webResearch, useLibrary },
      });
      projectId = String(project.id);
      if (docKind === "pdf") await api.attachPdf(projectId, file!);
      else await api.attachUrl(projectId, url.trim());
      router.push(`/videos/${projectId}?generate=1`);
    } catch (err) {
      if (projectId) api.deleteProject(projectId).catch(() => undefined); // don't leave an empty video behind
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
      setBusy(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (source === "script") return; // the script tab has its own buttons
    if (source === "document") return startFromDocument();
    if (!idea.trim()) {
      setError("Write an idea first, or pick one of the examples.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const project = await api.createProject({
        title: titleFrom(idea),
        topic: idea.trim(),
        settings: { language, length, audience, level, animationStyle: style, templateId, voice, soundEffects, webResearch, useLibrary },
      });
      router.push(`/videos/${project.id}?generate=1`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
      setBusy(false);
    }
  }

  return (
    <main className="flex w-full px-6 sm:px-10 xl:px-16 flex-1 flex-col gap-8 pt-10 pb-16">
      {/* Hero */}
      <section className="relative flex flex-wrap items-center gap-10 overflow-hidden rounded-3xl bg-brand px-14 py-12 text-on-brand xl:px-20 max-sm:px-7 max-sm:pt-10">
        <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-2">
          <span className="ml-1.5 font-medium italic text-[40px] leading-none max-sm:text-[30px] 2xl:text-[52px]">Explain anything</span>
          <h1 className="m-0 font-extrabold tracking-tight text-[72px] leading-[0.95] uppercase max-sm:text-5xl 2xl:text-[96px]">
            In Motion.
          </h1>
          <p className="mt-4 mb-0 max-w-[520px] text-[17px] leading-relaxed text-on-brand-muted">
            Type an idea. Animora writes the script, breaks it into scenes and animates every one — in about a minute.
          </p>
        </div>
        <HeroArt />
      </section>

      {/* Idea + style */}
      <form onSubmit={onSubmit} className="grid items-stretch gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card className="flex min-w-0 flex-col gap-5">
          <div role="tablist" aria-label="How to start" className="flex gap-1 self-start rounded-full bg-blush-soft p-1">
            {(["topic", "document", "script"] as const).map((t) => (
              <button key={t} type="button" role="tab" aria-selected={source === t} onClick={() => setSource(t)}
                className={`min-h-10 cursor-pointer rounded-full px-4 text-[13px] font-semibold transition-colors ${
                  source === t ? "bg-brand text-on-brand" : "text-brand-dark hover:bg-blush"}`}>
                {t === "topic" ? "Describe a topic" : t === "document" ? "PDF or link" : "Paste a script"}
              </button>
            ))}
          </div>
          <DuoHeading script="Your" title={source === "topic" ? "Idea" : source === "document" ? "Source" : "Script"} />
          {source === "document" ? (
            <DocumentSource kind={docKind} onKind={(k) => { setDocKind(k); setError(null); }}
              file={file} onFile={(f) => { setFile(f); setError(null); }}
              url={url} onUrl={(u) => { setUrl(u); setError(null); }}
              focus={idea} onFocus={(f) => setIdea(f.slice(0, MAX))} error={error} />
          ) : source === "script" ? (
            <PasteScript settings={{ language, length, audience, level, animationStyle: style, templateId, voice, soundEffects, webResearch, useLibrary }} onLanguage={setLanguage} />
          ) : (
          <>
          <label htmlFor="idea" className="text-sm text-muted-strong">
            What would you like to explain? A topic, a question, or a few sentences.
          </label>
          <textarea
            id="idea"
            value={idea}
            maxLength={MAX}
            onChange={(e) => {
              setIdea(e.target.value.slice(0, MAX));
              if (error) setError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) e.currentTarget.form?.requestSubmit();
            }}
            placeholder="For example: How does a vaccine teach your body to fight a virus?"
            className="min-h-40 w-full flex-1 resize-y rounded-2xl xl:min-h-56 border-[1.5px] border-line bg-paper p-[18px] text-[17px] leading-[1.55] text-ink placeholder:text-muted/70 focus:border-brand focus:shadow-[0_0_0_3px_rgba(179,25,31,.15)] focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => {
                    setIdea(ex);
                    setError(null);
                  }}
                  className="min-h-10 cursor-pointer rounded-full border border-line-strong bg-chip px-3.5 py-2.5 text-[13px] font-medium text-brand-dark transition-colors hover:border-brand hover:bg-brand hover:text-on-brand"
                >
                  {ex}
                </button>
              ))}
            </div>
            <span className="flex items-center gap-2 text-[13px] text-muted tabular-nums">
              <MicButton lang={speechLang(language)} onText={(t) => setIdea((v) => (v ? `${v} ${t}` : t).slice(0, MAX))} />
              {idea.length}/{MAX}
            </span>
          </div>
          {error && <ErrorNote>{error}</ErrorNote>}
          </>
          )}
        </Card>

        <Card className="flex min-w-0 flex-col gap-[18px]">
          <DuoHeading script="The" title="Style" />
          <div className="grid grid-cols-2 gap-3.5">
            <SelectField label="Language" options={LANGUAGES} value={language} onChange={(e) => setLanguage(e.target.value)} />
            <SelectField label="Length" options={LENGTHS} value={length} onChange={(e) => setLength(e.target.value)} />
            <SelectField label="Audience" options={AUDIENCES} value={audience} onChange={(e) => setAudience(e.target.value)} />
            <SelectField label="Level" options={LEVELS} value={level} onChange={(e) => setLevel(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <SelectField label="Web research" options={WEB} value={webResearch} onChange={(e) => setWebResearch(e.target.value)} />
            <span className="text-xs text-muted">
              Auto searches the web for recent or news topics, so numbers and dates are current and cited.
            </span>
          </div>
          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <input type="checkbox" checked={useLibrary} onChange={(e) => setUseLibrary(e.target.checked)}
              className="size-4 accent-[var(--color-brand)]" />
            Use my library <span className="text-muted">(facts from <a href="/library" className="text-brand underline">your documents</a>, cited)</span>
          </label>
          <VoicePicker value={voice} language={language} onChange={setVoice} />
          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <input type="checkbox" checked={soundEffects} onChange={(e) => setSoundEffects(e.target.checked)}
              className="size-4 accent-[var(--color-brand)]" />
            Sound effects <span className="text-muted">(whoosh on scene changes, a chime at the end)</span>
          </label>
          <FieldLabel>Template</FieldLabel>
          <div role="radiogroup" aria-label="Template" className="grid gap-2.5 sm:grid-cols-2">
            {templates === null && <Spinner />}
            {templates?.length === 0 && (
              <p className="m-0 text-sm text-muted">
                Couldn&apos;t load the styles, so the default style will be used.{" "}
                <button type="button" onClick={loadTemplates}
                  className="cursor-pointer font-semibold text-brand underline hover:text-brand-dark">Try again</button>
              </p>
            )}
            {templates?.map((t) => {
              const on = templateId === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  onClick={() => setTemplateId(t.id)}
                  title={t.description}
                  className={`flex cursor-pointer items-center gap-3 rounded-2xl border-[1.5px] p-2.5 text-left transition-colors ${
                    on ? "border-brand bg-blush-pale" : "border-line-strong bg-paper hover:border-brand"
                  }`}
                >
                  {t.preview && (
                    // eslint-disable-next-line @next/next/no-img-element -- served by the backend
                    <img src={templateAssetUrl(t.id)(t.preview)} alt="" className="aspect-[9/16] w-14 flex-none rounded-lg bg-card object-cover object-top" />
                  )}
                  <span className="flex min-w-0 flex-col gap-1">
                    <span className="flex items-center gap-2">
                      <strong className="text-sm text-ink">{t.name}</strong>
                      {on && <span className="rounded-full bg-brand px-2 py-0.5 text-[10px] font-bold text-on-brand">Selected</span>}
                    </span>
                    <span className="line-clamp-3 text-xs leading-snug text-muted">{t.description}</span>
                  </span>
                </button>
              );
            })}
          </div>
          {source !== "script" && <button
            type="submit"
            disabled={busy}
            className="mt-auto flex h-14 cursor-pointer items-center justify-center gap-2.5 rounded-full bg-brand text-base font-semibold text-on-brand transition-colors hover:bg-brand-dark disabled:cursor-wait disabled:opacity-70"
          >
            {busy ? (
              <>
                <Spinner className="border-on-brand/30 border-t-on-brand" /> Creating…
              </>
            ) : (
              <>
                Generate scenes <ArrowIcon />
              </>
            )}
          </button>}
          <button
            type="button"
            onClick={startInChat}
            disabled={starting || busy}
            className="flex h-12 cursor-pointer items-center justify-center gap-2 rounded-full border-[1.5px] border-brand text-sm font-semibold text-brand transition-colors hover:bg-blush disabled:cursor-wait disabled:opacity-70"
          >
            {starting ? <Spinner size={14} /> : null} Start in the chat instead
          </button>
          <span className="text-center text-xs text-muted">
            Brainstorm with the AI first, then ask it to write the script. You can edit every scene there too.
          </span>
        </Card>
      </form>

      {/* How it works */}
      <section className="grid grid-cols-[repeat(auto-fit,minmax(min(240px,100%),1fr))] gap-4">
        {STEPS.map((s) => (
          <div key={s.n} className="flex flex-col gap-2.5 rounded-3xl bg-brand p-6 text-on-brand">
            <span className="font-extrabold tracking-tight text-[28px] leading-none">{s.n}</span>
            <strong className="text-[17px]">{s.title}</strong>
            <span className="text-sm leading-[1.55] text-on-brand-muted">{s.body}</span>
          </div>
        ))}
      </section>
    </main>
  );
}

function HeroArt() {
  return (
    <div aria-hidden="true" className="relative h-[260px] min-w-[280px] flex-[1_1_300px] max-sm:hidden">
      <div className="absolute top-5 left-2.5 h-[140px] w-[200px] animate-float-a rounded-2xl bg-on-brand p-2.5 shadow-[0_18px_40px_rgba(60,0,0,.3)]">
        <div className="flex size-full items-end justify-center gap-2 rounded-[10px] bg-blush p-3.5">
          {["bg-brand", "bg-brand-dark", "bg-brand", "bg-brand-dark"].map((c, i) => (
            <div key={i} className={`w-4 animate-grow rounded ${c}`} style={{ animationDelay: `${i * 0.4}s` }} />
          ))}
        </div>
      </div>
      <div className="absolute right-0 bottom-0 h-[150px] w-[190px] animate-float-b rounded-2xl bg-on-brand p-2.5 shadow-[0_18px_40px_rgba(60,0,0,.3)]">
        <div className="relative flex size-full items-center justify-center rounded-[10px] bg-brand-dark">
          <div className="size-[70px] animate-spin-slow rounded-full border-[3px] border-dashed border-blush" />
          <div className="absolute size-[26px] animate-pulse-soft rounded-full bg-on-brand" />
        </div>
      </div>
    </div>
  );
}

function DocumentSource({ kind, onKind, file, onFile, url, onUrl, focus, onFocus, error }: {
  kind: "pdf" | "url"; onKind: (k: "pdf" | "url") => void;
  file: File | null; onFile: (f: File | null) => void;
  url: string; onUrl: (u: string) => void;
  focus: string; onFocus: (f: string) => void;
  error: string | null;
}) {
  const [over, setOver] = useState(false);
  return (
    <>
      <span className="text-sm text-muted-strong">
        Animora reads the document and builds the video from its facts, not from the AI&apos;s memory.
      </span>
      <div role="radiogroup" aria-label="Source type" className="grid grid-cols-2 gap-2.5">
        {(["pdf", "url"] as const).map((k) => (
          <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => onKind(k)}
            className={`min-h-11 cursor-pointer rounded-xl border-[1.5px] text-[13px] font-semibold transition-colors ${
              kind === k ? "border-brand bg-blush-pale text-brand" : "border-line-strong bg-paper text-muted-strong hover:border-brand"}`}>
            {k === "pdf" ? "Upload a PDF" : "Paste a link"}
          </button>
        ))}
      </div>
      {kind === "pdf" ? (
        <label
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            const f = e.dataTransfer.files[0];
            if (f) onFile(f);
          }}
          className={`flex min-h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-[1.5px] border-dashed p-6 text-center transition-colors xl:min-h-48 ${
            over ? "border-brand bg-blush-pale" : "border-line-strong bg-paper hover:border-brand"}`}>
          <input type="file" accept="application/pdf,.pdf" className="sr-only"
            onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
          {file ? (
            <>
              <strong className="text-sm text-ink">{file.name}</strong>
              <span className="text-xs text-muted">{(file.size / 1024 / 1024).toFixed(1)} MB · click to choose another</span>
            </>
          ) : (
            <>
              <strong className="text-sm text-brand">Drop a PDF here, or click to choose</strong>
              <span className="text-xs text-muted">Up to 15 MB. Text PDFs only: scanned pages can&apos;t be read yet.</span>
            </>
          )}
        </label>
      ) : (
        <input type="url" inputMode="url" value={url} onChange={(e) => onUrl(e.target.value)} maxLength={2000}
          placeholder="https://en.wikipedia.org/wiki/Retrieval-augmented_generation"
          className="h-14 w-full rounded-2xl border-[1.5px] border-line bg-paper px-[18px] text-[15px] text-ink placeholder:text-muted/70 focus:border-brand focus:shadow-[0_0_0_3px_rgba(179,25,31,.15)] focus:outline-none" />
      )}
      <label htmlFor="focus" className="text-sm text-muted-strong">What should the video focus on? <span className="text-muted">(optional)</span></label>
      <input id="focus" value={focus} onChange={(e) => onFocus(e.target.value)}
        placeholder="For example: just the three steps of how it works"
        className="h-12 w-full rounded-2xl border-[1.5px] border-line bg-paper px-[18px] text-[15px] text-ink placeholder:text-muted/70 focus:border-brand focus:outline-none" />
      {error && <ErrorNote>{error}</ErrorNote>}
    </>
  );
}
