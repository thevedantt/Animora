"use client";

// Draws one frame: the template's fixed layers plus the AI's slot content.
// Works for any template pack; nothing in here knows about template1.

import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { Layer, SceneContent, TemplateData, TextStyle } from "./types";
import { Visual } from "./Visuals";

type Props = {
  template: TemplateData;
  scene: SceneContent;
  /** Turns a pack-relative path ("backgrounds/cover.svg") into a URL. */
  assetUrl: (path: string) => string;
  /** Display width in CSS px. The frame keeps the template's aspect ratio. */
  width?: number;
  /** Play the enter animations. Off for thumbnails and still frames. */
  animate?: boolean;
  /** Seconds into this scene. Set by the video renderer, which then drives captions from time, not a timer. */
  elapsed?: number;
  /** Draw only the caption layer, or everything but it. The video draws captions above the scene transitions. */
  layers?: "all" | "captions" | "no-captions";
  /** Picks fixed template text ("i18n:<key>") from manifest.strings. */
  language?: string;
};

/** "i18n:follow" becomes strings.follow[language], falling back to English. */
function localize(text: string | null | undefined, strings: Record<string, Record<string, string>> | undefined, language: string) {
  if (!text?.startsWith("i18n:")) return text;
  const entry = strings?.[text.slice(5)];
  return entry?.[language] ?? entry?.en;
}

export function SceneRenderer({ template, scene, assetUrl, width = 360, animate = true, elapsed, layers = "all", language = "en" }: Props) {
  const { manifest } = template;
  const def = template.scenes[scene.type];
  const { width: W, height: H } = manifest.canvas;
  const scale = width / W;

  if (!def) {
    return (
      <div style={{ width, height: H * scale, display: "grid", placeItems: "center", background: "#222", color: "#fff" }}>
        Unknown scene type: {scene.type}
      </div>
    );
  }

  return (
    <div style={{ width, height: H * scale, overflow: "hidden", position: "relative" }}>
      <TemplateFonts template={template} assetUrl={assetUrl} />
      <div
        style={{
          width: W,
          height: H,
          position: "absolute",
          left: 0,
          top: 0,
          transform: `scale(${scale})`,
          transformOrigin: "0 0",
        }}
      >
        {def.layers.map((layer, i) => (layers === "captions") !== (layer.kind === "caption") && layers !== "all" ? null : (
          <LayerView
            key={i}
            layer={layer}
            styles={manifest.styles}
            slots={scene.slots}
            scene={scene}
            assetUrl={assetUrl}
            animate={animate}
            elapsed={elapsed}
            strings={manifest.strings}
            language={language}
          />
        ))}
      </div>
    </div>
  );
}

function LayerView({
  layer,
  styles,
  slots,
  scene,
  assetUrl,
  animate,
  elapsed,
  strings,
  language,
}: {
  layer: Layer;
  strings?: Record<string, Record<string, string>>;
  language: string;
  styles: Record<string, TextStyle>;
  slots: Record<string, string>;
  scene: SceneContent;
  assetUrl: (p: string) => string;
  animate: boolean;
  elapsed?: number;
}) {
  const [x, y, w, h] = layer.box;
  const box: CSSProperties = { position: "absolute", left: x, top: y, width: w, height: h };
  const enter = layer.enter && layer.enter !== "none" ? layer.enter : undefined;
  // Video renders pass the time in and get frame-exact motion; the browser preview uses CSS keyframes.
  const motion: CSSProperties =
    elapsed !== undefined
      ? enterMotion(enter, elapsed - (layer.delay ?? 0), layer.kind === "text" || (layer.kind === "image" && !!layer.slot))
      : animate && enter
        ? { animation: `anm-${enter} 0.7s cubic-bezier(.2,.8,.2,1) ${layer.delay ?? 0}s both` }
        : {};

  let content: ReactNode = null;

  if (layer.kind === "caption") {
    content = (
      <Caption
        narration={scene.narration}
        duration={scene.duration}
        maxWords={layer.maxWords ?? 3}
        style={styles[layer.style ?? ""] ?? {}}
        highlightStyle={styles[layer.highlight?.style ?? "highlight"]}
        width={w}
        height={h}
        animate={animate}
        elapsed={elapsed}
        wordStarts={scene.wordStarts}
      />
    );
  } else if (layer.kind === "flow") {
    // The flow moves its own camera, so it takes no enter motion.
    return (
      <div style={{ ...box, overflow: "hidden" }}>
        <FlowView layer={layer} slots={slots} style={styles[layer.style ?? ""] ?? {}}
          highlightStyle={styles.highlight} assetUrl={assetUrl} elapsed={elapsed} />
      </div>
    );
  } else if (layer.kind === "chart" || layer.kind === "timeline" || layer.kind === "diagram" || layer.kind === "map") {
    // Data visuals animate themselves from `elapsed`.
    return (
      <div style={{ ...box }}>
        <Visual layer={layer} slots={slots} style={styles[layer.style ?? ""] ?? {}} accent={styles.highlight?.background ?? "#F5C518"}
          assetUrl={assetUrl} elapsed={elapsed} />
      </div>
    );
  } else if (layer.kind === "rect") {
    content = <div style={{ width: "100%", height: "100%", background: layer.fill ?? "transparent" }} />;
  } else if (layer.kind === "image") {
    const value = layer.slot ? slots[layer.slot] : undefined;
    if (layer.choices) {
      const keys = Object.keys(layer.choices);
      const pick = value && layer.choices[value] ? value : keys[0];
      content = (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={assetUrl(layer.choices[pick])} alt="" draggable={false}
          style={{ width: "100%", height: "100%", objectFit: "contain", objectPosition: "bottom", display: "block" }} />
      );
      return <div style={{ ...box, ...motion }}>{content}</div>;
    }
    const isUrl = !!value && /^(https?:|data:|\/)/.test(value);
    // An icon from the pack (the backend maps the AI's keyword to "components/icons/<name>.svg").
    const packAsset = !!value && value.startsWith("components/");
    const src = isUrl || packAsset ? value! : layer.src ?? layer.fallback;
    if (!src) return null;
    content = (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={isUrl ? src : assetUrl(src)}
        alt=""
        draggable={false}
        style={{ width: "100%", height: "100%", objectFit: isUrl ? "cover" : "contain", display: "block" }}
      />
    );
  } else {
    const text = layer.slot ? slots[layer.slot] : localize(layer.text, strings, language);
    if (!text) return null;
    const highlight = layer.highlight ? slots[layer.highlight.slot] : undefined;
    content = (
      <FitText
        text={text}
        highlight={highlight}
        style={styles[layer.style ?? ""] ?? {}}
        highlightStyle={styles[layer.highlight?.style ?? "highlight"]}
        width={w}
        height={h}
      />
    );
  }

  return <div style={{ ...box, ...motion }}>{content}</div>;
}

/**
 * Narration shown a few words at a time, current word boxed (TikTok-style).
 * Still frames show the first group with its last word boxed. When animating,
 * words advance evenly over the scene duration; the video renderer can swap
 * this timing for real word timestamps from the voiceover later.
 */
function Caption({
  narration,
  duration,
  maxWords,
  style,
  highlightStyle,
  width,
  height,
  animate,
  elapsed,
  wordStarts,
}: {
  narration: string;
  duration: number;
  maxWords: number;
  style: TextStyle;
  highlightStyle?: TextStyle;
  width: number;
  height: number;
  animate: boolean;
  elapsed?: number;
  wordStarts?: number[];
}) {
  const words = narration.split(/\s+/).filter(Boolean);
  const [timerIndex, setIndex] = useState(animate ? 0 : Math.min(maxWords, words.length) - 1);
  // Video renders pass the time in, so every frame is the same on every run.
  let index = timerIndex;
  if (elapsed !== undefined && words.length > 0) {
    if (wordStarts?.length === words.length) {
      // Word start times from the voice clip: the highlight follows the spoken word.
      index = 0;
      while (index + 1 < words.length && wordStarts[index + 1] <= elapsed) index++;
    } else {
      index = Math.min(words.length - 1, Math.floor((elapsed / duration) * words.length));
    }
  }
  useEffect(() => {
    if (!animate || elapsed !== undefined || words.length === 0) return;
    // Restart the word animation whenever the narration or timing changes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setIndex(0);
    const step = (duration * 1000) / words.length;
    const t = setInterval(() => setIndex((i) => (i + 1 < words.length ? i + 1 : i)), step);
    return () => clearInterval(t);
  }, [animate, duration, narration, elapsed]); // eslint-disable-line react-hooks/exhaustive-deps
  if (words.length === 0) return null;
  const start = Math.floor(Math.max(0, index) / maxWords) * maxWords;
  const group = words.slice(start, start + maxWords);
  const current = Math.max(0, index) - start;
  // Long words: scale down so the line never overflows (bold caps ≈ 0.62em per character).
  const chars = group.join(" ").length + 1;
  const fontSize = Math.min(style.size ?? 64, width / (chars * 0.62));
  return (
    <div style={{ width, height, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div
        style={{
          fontFamily: fontStack(style.font),
          fontWeight: style.weight,
          fontSize,
          color: style.color,
          letterSpacing: style.letterSpacing != null ? `${style.letterSpacing}em` : undefined,
          textTransform: style.transform ?? "none",
          lineHeight: style.lineHeight ?? 1.1,
          textAlign: "center",
          whiteSpace: "nowrap",
        }}
      >
        {group.map((word, i) => (
          <span key={start + i}>
            {i > 0 && " "}
            <span
              style={
                i === current
                  ? { background: highlightStyle?.background ?? "#F5C518", color: highlightStyle?.color, padding: `0 ${highlightStyle?.paddingX ?? 10}px`, borderRadius: 6 }
                  : undefined
              }
            >
              {word}
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Text that shrinks from style.size down to style.minSize until it fits its box. */
export function FitText({
  text,
  highlight,
  style,
  highlightStyle,
  width,
  height,
}: {
  text: string;
  highlight?: string;
  style: TextStyle;
  highlightStyle?: TextStyle;
  width: number;
  height: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const max = style.size ?? 48;
  const min = style.minSize ?? max;
  const boxed = !!style.border || !!style.background;

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const overflows = () => el.scrollHeight > height + 1 || el.scrollWidth > width + 1;
    const fit = () => {
      let size = max;
      el.style.fontSize = `${size}px`;
      // Shrink to minSize. If it still doesn't fit (e.g. one very long word),
      // keep going down to half of minSize: smaller text beats clipped text.
      const floor = Math.max(8, Math.round(min * 0.5));
      while (size > floor && overflows()) {
        size = Math.max(floor, size - Math.max(1, Math.round(size * 0.04)));
        el.style.fontSize = `${size}px`;
      }
    };
    fit();
    document.fonts?.ready.then(fit);
  }, [text, highlight, max, min, width, height]);

  const align = style.align ?? "left";
  const outer: CSSProperties = {
    width: "100%",
    height: "100%",
    display: "flex",
    flexDirection: "column",
    justifyContent: "center",
    alignItems: align === "center" ? "center" : align === "right" ? "flex-end" : "flex-start",
  };
  const inner: CSSProperties = {
    maxWidth: width,
    maxHeight: boxed ? undefined : height,
    fontFamily: fontStack(style.font),
    fontWeight: style.weight,
    fontSize: max,
    color: style.color,
    lineHeight: style.lineHeight ?? 1.15,
    letterSpacing: style.letterSpacing != null ? `${style.letterSpacing}em` : undefined,
    textAlign: align,
    textTransform: style.transform ?? "none",
    overflowWrap: "normal",
    wordBreak: "keep-all",
    whiteSpace: "pre-line", // the AI can use line breaks, e.g. a short list on a board
    ...(boxed
      ? {
          background: style.background,
          border: style.border ? `3px solid ${style.border}` : undefined,
          padding: `0.25em ${style.paddingX ?? 16}px`,
          whiteSpace: "nowrap",
        }
      : {}),
  };

  return (
    <div style={outer}>
      <div ref={ref} style={inner}>
        {withHighlight(text, highlight, highlightStyle)}
      </div>
    </div>
  );
}

function withHighlight(text: string, phrase: string | undefined, hs: TextStyle | undefined): ReactNode {
  if (!phrase) return text;
  const at = text.toLowerCase().indexOf(phrase.toLowerCase());
  if (at < 0) return text;
  // Punctuation right after the phrase goes inside the band; outside, the band's padding leaves "words ."
  const end = at + phrase.length + (/^[.,!?;:।]+/.exec(text.slice(at + phrase.length))?.[0].length ?? 0);
  return (
    <>
      {text.slice(0, at)}
      <span
        style={{
          // Marker band instead of a full box, so it doesn't cover the line above.
          background: `linear-gradient(to bottom, transparent 10%, ${hs?.background ?? "#000"} 10%, ${hs?.background ?? "#000"} 94%, transparent 94%)`,
          color: hs?.color ?? "#fff",
          padding: `0 ${hs?.paddingX ?? 12}px`,
          boxDecorationBreak: "clone",
          WebkitBoxDecorationBreak: "clone",
        }}
      >
        {text.slice(at, end)}
      </span>
      {text.slice(end)}
    </>
  );
}

/** @font-face rules for the pack's fonts, plus the enter animations. */
function TemplateFonts({ template, assetUrl }: { template: TemplateData; assetUrl: (p: string) => string }) {
  const faces = template.manifest.fonts
    .map(
      (f) =>
        `@font-face{font-family:"${f.family}";src:url("${assetUrl(f.src)}");font-weight:${f.weight};font-display:block}`,
    )
    .join("");
  return <style>{faces + KEYFRAMES}</style>;
}

const KEYFRAMES = `
@keyframes anm-fade{from{opacity:0}to{opacity:1}}
@keyframes anm-slide-up{from{opacity:0;transform:translateY(60px)}to{opacity:1;transform:none}}
@keyframes anm-zoom-in{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:none}}
@keyframes anm-pop{0%{opacity:0;transform:scale(.6)}70%{opacity:1;transform:scale(1.06)}100%{transform:none}}
`;

/** Latin glyphs come from the style's font; Devanagari falls through to the bundled Noto face. */
export function fontStack(font: string | undefined): string | undefined {
  return font ? `"${font}", "Animora Devanagari", system-ui, sans-serif` : undefined;
}

// Flow diagram geometry, in template pixels inside the layer box. Top to bottom suits 9:16: every node
// stays in view, so there is no camera move and nothing gets cropped.
const NODE = 170; // circle diameter
const MAX_PITCH = 270; // centre to centre
const LABEL_X = 330; // labels sit to the right of the circles
const ARROW_SECONDS = 0.6;
const POP_AT = 0.45;
export const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const clamp01 = (t: number) => Math.min(1, Math.max(0, t));

/**
 * A column of icon nodes joined by arrows, with one node lit (slot <slot>Active). Each step draws the arrow
 * into the lit node, then hands the highlight over from the previous node, so consecutive flow scenes read
 * as one diagram. The first step builds the nodes in one by one. Without `elapsed` (previews) it shows the
 * end state.
 */
function FlowView({ layer, slots, style, highlightStyle, assetUrl, elapsed }: {
  layer: Layer;
  slots: Record<string, string>;
  style: TextStyle;
  highlightStyle?: TextStyle;
  assetUrl: (p: string) => string;
  elapsed?: number;
}) {
  const key = layer.slot ?? "node";
  const [, , w, h] = layer.box;
  const nodes: { label: string; icon?: string }[] = [];
  for (let i = 1; i <= (layer.maxNodes ?? 4); i++) {
    const label = slots[`${key}${i}`];
    if (label) nodes.push({ label, icon: slots[`${key}${i}Icon`] });
  }
  if (nodes.length === 0) return null;
  const active = Math.min(nodes.length, Math.max(1, Number(slots[`${key}Active`]) || 1)) - 1;
  const t = elapsed ?? 99;
  const pitch = Math.min(MAX_PITCH, (h - NODE - 40) / Math.max(1, nodes.length - 1));
  const top = (h - (nodes.length - 1) * pitch) / 2; // centre of the first node
  const ys = nodes.map((_, i) => top + i * pitch);
  const cx = LABEL_X / 2 + 20;
  const ink = style.color ?? "#151515";
  const lit = highlightStyle?.background ?? "#F5C518";
  const drawIn = active === 0 ? 1 : easeInOut(clamp01((t - 0.1) / ARROW_SECONDS));
  const pop = clamp01((t - (active === 0 ? 0.2 + 0.15 * nodes.length : POP_AT)) / 0.45);

  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: w, height: h }}>
      <svg style={{ position: "absolute", left: 0, top: 0 }} width={w} height={h}>
        {ys.slice(1).map((y, i) => {
          const y1 = ys[i] + NODE / 2 + 18;
          const y2 = y - NODE / 2 - 30;
          const len = y2 - y1;
          const shown = i + 1 < active ? 1 : i + 1 === active ? drawIn : 0;
          return (
            <g key={i}>
              <line x1={cx} y1={y1} x2={cx} y2={y2 + 16} stroke={ink} strokeOpacity={0.18} strokeWidth={9} strokeDasharray="3 20" strokeLinecap="round" />
              <line x1={cx} y1={y1} x2={cx} y2={y2} stroke={ink} strokeWidth={11} strokeLinecap="round"
                strokeDasharray={len} strokeDashoffset={len * (1 - shown)} />
              <path d={`M ${cx - 24} ${y2 - 4} L ${cx} ${y2 + 26} L ${cx + 24} ${y2 - 4} Z`} fill={ink} opacity={shown >= 0.98 ? 1 : 0} />
            </g>
          );
        })}
      </svg>
      {nodes.map((n, i) => {
        // How lit this node is: the active one lights up as the previous one hands over.
        const litness = i === active ? easeOutBack(pop) : i === active - 1 ? 1 - easeInOut(pop) : 0;
        const appear = active === 0 ? easeOutCubic(clamp01((t - 0.1 - 0.15 * i) / 0.4)) : 1;
        const faded = i > active ? 0.35 : i === active ? 0.35 + 0.65 * clamp01(pop * 1.5) : 1;
        const iconSrc = n.icon && n.icon.startsWith("components/") ? assetUrl(n.icon) : undefined;
        return (
          <div key={i} style={{ position: "absolute", left: 20, top: ys[i] - NODE / 2, width: w - 60, height: NODE,
            opacity: appear * faded, transform: `translateY(${(1 - appear) * 40}px)`, display: "flex", alignItems: "center" }}>
            <div style={{ width: NODE, height: NODE, flex: "none", marginLeft: cx - 20 - NODE / 2, borderRadius: "50%",
              border: `10px solid ${ink}`, background: "#FFFFFF", position: "relative", display: "grid", placeItems: "center",
              transform: `scale(${1 + 0.1 * litness})`, boxShadow: `0 ${14 * clamp01(litness)}px 0 ${ink}` }}>
              <div style={{ position: "absolute", inset: 0, borderRadius: "50%", background: lit, opacity: clamp01(litness) }} />
              {iconSrc ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={iconSrc} alt="" draggable={false} style={{ position: "relative", width: NODE * 0.54, height: NODE * 0.54 }} />
              ) : (
                <span style={{ position: "relative", fontFamily: fontStack(style.font), fontWeight: 900, fontSize: 80, color: ink }}>{i + 1}</span>
              )}
            </div>
            <div style={{ marginLeft: LABEL_X - cx - NODE / 2 + 20, width: w - LABEL_X - 60, height: NODE }}>
              <FitText text={n.label} style={{ ...style, align: "left" }} width={w - LABEL_X - 60} height={NODE} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

const ENTER_SECONDS = 0.6;
export const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
// Overshoots a little, then settles: the "pop" feel without a physics spring.
export const easeOutBack = (t: number) => 1 + 2.2 * Math.pow(t - 1, 3) + 1.2 * Math.pow(t - 1, 2);

/**
 * Enter animation and idle drift at time t (seconds since the layer's delay), as a pure function of time,
 * so every rendered frame is the same on every run. Elements that move keep a slow float after entering,
 * so no frame looks frozen.
 */
export function enterMotion(enter: string | undefined, t: number, float: boolean): CSSProperties {
  const idle = float ? Math.sin(Math.max(0, t) * 1.6) * 4 : 0;
  if (!enter) return idle ? { transform: `translateY(${idle}px)` } : {};
  if (t <= 0) return { opacity: 0 };
  const p = Math.min(1, t / ENTER_SECONDS);
  const e = easeOutCubic(p);
  switch (enter) {
    case "fade":
      return { opacity: e, transform: `translateY(${idle}px)` };
    case "slide-up":
      return { opacity: Math.min(1, p * 2), transform: `translateY(${(1 - e) * 90 + idle}px)` };
    case "zoom-in":
      return { opacity: Math.min(1, p * 2), transform: `translateY(${idle}px) scale(${0.8 + 0.2 * e})` };
    case "pop":
      return { opacity: Math.min(1, p * 3), transform: `translateY(${idle}px) scale(${0.5 + 0.5 * easeOutBack(p)})` };
    default:
      return {};
  }
}
