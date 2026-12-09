"use client";

// Draws one frame: the template's fixed layers plus the AI's slot content.
// Works for any template pack; nothing in here knows about template1.

import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { Layer, SceneContent, TemplateData, TextStyle } from "./types";

type Props = {
  template: TemplateData;
  scene: SceneContent;
  /** Turns a pack-relative path ("backgrounds/cover.svg") into a URL. */
  assetUrl: (path: string) => string;
  /** Display width in CSS px. The frame keeps the template's aspect ratio. */
  width?: number;
  /** Play the enter animations. Off for thumbnails and still frames. */
  animate?: boolean;
};

export function SceneRenderer({ template, scene, assetUrl, width = 360, animate = true }: Props) {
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
        {def.layers.map((layer, i) => (
          <LayerView
            key={i}
            layer={layer}
            styles={manifest.styles}
            slots={scene.slots}
            scene={scene}
            assetUrl={assetUrl}
            animate={animate}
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
}: {
  layer: Layer;
  styles: Record<string, TextStyle>;
  slots: Record<string, string>;
  scene: SceneContent;
  assetUrl: (p: string) => string;
  animate: boolean;
}) {
  const [x, y, w, h] = layer.box;
  const box: CSSProperties = { position: "absolute", left: x, top: y, width: w, height: h };
  const motion: CSSProperties =
    animate && layer.enter && layer.enter !== "none"
      ? { animation: `anm-${layer.enter} 0.7s cubic-bezier(.2,.8,.2,1) ${layer.delay ?? 0}s both` }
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
      />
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
    const src = isUrl ? value! : layer.src ?? layer.fallback;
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
    const text = layer.slot ? slots[layer.slot] : layer.text;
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
}: {
  narration: string;
  duration: number;
  maxWords: number;
  style: TextStyle;
  highlightStyle?: TextStyle;
  width: number;
  height: number;
  animate: boolean;
}) {
  const words = narration.split(/\s+/).filter(Boolean);
  const [index, setIndex] = useState(animate ? 0 : Math.min(maxWords, words.length) - 1);
  useEffect(() => {
    if (!animate || words.length === 0) return;
    setIndex(0);
    const step = (duration * 1000) / words.length;
    const t = setInterval(() => setIndex((i) => (i + 1 < words.length ? i + 1 : i)), step);
    return () => clearInterval(t);
  }, [animate, duration, narration]); // eslint-disable-line react-hooks/exhaustive-deps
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
          fontFamily: style.font ? `"${style.font}", system-ui, sans-serif` : undefined,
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
function FitText({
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
    fontFamily: style.font ? `"${style.font}", system-ui, sans-serif` : undefined,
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
  const end = at + phrase.length;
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
