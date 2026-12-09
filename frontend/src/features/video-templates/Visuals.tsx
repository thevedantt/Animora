"use client";

// Data visuals: chart, timeline, diagram and map layers. Same contract as the flow layer: numbered item slots
// (<slot>1..N plus per-item extras), drawn from `elapsed` so every rendered frame is deterministic. Without
// `elapsed` (previews) each shows its end state. Colours come from the template: ink = the layer style's
// colour, accent = the highlight background, so the visuals fit light and dark packs alike.

import { geoEqualEarth, geoMercator, geoPath } from "d3-geo";
import type { Feature, FeatureCollection } from "geojson";
import { clamp01, easeInOut, easeOutBack, easeOutCubic, FitText, fontStack } from "./SceneRenderer";
import type { Layer, TextStyle } from "./types";
// Natural Earth, India's point of view (backend/scripts/build_geo.py). Never replace with a default world file.
import indiaGeo from "./geo/india.json";
import worldGeo from "./geo/world.json";

type Props = {
  layer: Layer;
  slots: Record<string, string>;
  style: TextStyle;
  accent: string;
  assetUrl: (p: string) => string;
  elapsed?: number;
};

function items(layer: Layer, slots: Record<string, string>) {
  const key = layer.slot ?? "item";
  const out: { i: number; label: string; get: (suffix: string) => string | undefined }[] = [];
  for (let i = 1; i <= (layer.maxNodes ?? 4); i++) {
    const label = slots[`${key}${i}`];
    if (label) out.push({ i, label, get: (suffix) => slots[`${key}${i}${suffix}`] });
  }
  return out;
}

const num = (v: string | undefined) => Number(String(v ?? "").replace(/,/g, ""));
/** 24161.69 -> "24,161.69" (Indian grouping: 1,00,000), keeping the decimals the source gave. */
const grouped = (v: string) => {
  const n = num(v);
  const decimals = (v.split(".")[1] ?? "").length;
  return Number.isFinite(n) ? n.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) : v;
};

export function Visual(props: Props) {
  switch (props.layer.kind) {
    case "chart":
      return <ChartView {...props} />;
    case "timeline":
      return <TimelineView {...props} />;
    case "diagram":
      return <DiagramView {...props} />;
    case "map":
      return <MapView {...props} />;
    default:
      return null;
  }
}

function SourceLine({ text, style, width, top }: { text?: string; style: TextStyle; width: number; top: number }) {
  if (!text) return null;
  return (
    <div style={{ position: "absolute", left: 0, top, width, textAlign: "center", fontFamily: fontStack(style.font),
      fontWeight: 600, fontSize: 30, color: style.color, opacity: 0.7 }}>
      Source: {text.replace(/^source:\s*/i, "")}
    </div>
  );
}

// Chart ---------------------------------------------------------------------------------------------------

function ChartView({ layer, slots, style, accent, elapsed }: Props) {
  const key = layer.slot ?? "bar";
  const [, , w, h] = layer.box;
  const data = items(layer, slots).map((it) => ({ ...it, value: num(it.get("Value")), shown: grouped(it.get("Value") ?? "") }));
  if (data.length < 2) return null;
  const t = elapsed ?? 99;
  const unit = slots[`${key}Unit`] ?? "";
  const lit = Number(slots[`${key}Highlight`]) || 0;
  const ink = style.color ?? "#151515";
  const max = Math.max(...data.map((d) => d.value), 1e-9);
  const font = fontStack(style.font);
  const chartH = h - 90; // room for the source line

  if (slots[`${key}Kind`] === "line" && data.length >= 3) {
    const pad = 90;
    const xs = data.map((_, k) => pad + (k * (w - 2 * pad)) / (data.length - 1));
    const ys = data.map((d) => 120 + (1 - d.value / max) * (chartH - 300));
    const points = xs.map((x, k) => `${x},${ys[k]}`).join(" ");
    const length = xs.slice(1).reduce((sum, x, k) => sum + Math.hypot(x - xs[k], ys[k + 1] - ys[k]), 0);
    const draw = easeInOut(clamp01((t - 0.2) / 1.6));
    return (
      <div style={{ position: "absolute", inset: 0 }}>
        <svg width={w} height={chartH} style={{ position: "absolute", left: 0, top: 0 }}>
          <line x1={pad - 40} x2={w - pad + 40} y1={chartH - 170} y2={chartH - 170} stroke={ink} strokeOpacity={0.25} strokeWidth={4} />
          {unit && <text x={pad - 40} y={40} fontFamily={font} fontWeight={800} fontSize={40} fill={ink} opacity={0.7}>in {unit}</text>}
          <polyline points={points} fill="none" stroke={ink} strokeWidth={12} strokeLinejoin="round" strokeLinecap="round"
            strokeDasharray={length} strokeDashoffset={length * (1 - draw)} />
          {data.map((d, k) => {
            const on = clamp01((draw * (data.length - 1) - k + 0.3) / 0.3);
            const hot = lit === d.i || (!lit && k === data.length - 1);
            return (
              <g key={d.i} opacity={on}>
                <circle cx={xs[k]} cy={ys[k]} r={hot ? 26 : 18} fill={hot ? accent : ink} stroke={ink} strokeWidth={6} />
                <text x={xs[k]} y={ys[k] - 46} textAnchor="middle" fontFamily={font} fontWeight={900} fontSize={hot ? 64 : 48} fill={ink}>
                  {d.shown}
                </text>
                <text x={xs[k]} y={chartH - 110} textAnchor="middle" fontFamily={font} fontWeight={800} fontSize={42} fill={ink} opacity={0.8}>
                  {d.label}
                </text>
              </g>
            );
          })}
        </svg>
        <SourceLine text={slots[`${key}Source`]} style={style} width={w} top={h - 60} />
      </div>
    );
  }

  // Horizontal bars: long labels fit on a 9:16 screen.
  const row = Math.min(230, chartH / data.length);
  const labelW = 300;
  const barMax = w - labelW - 30;
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      {data.map((d, k) => {
        const grow = easeOutCubic(clamp01((t - 0.2 - 0.18 * k) / 0.9));
        const hot = lit ? lit === d.i : d.value === max;
        const top = (chartH - row * data.length) / 2 + k * row;
        return (
          <div key={d.i} style={{ position: "absolute", left: 0, top, width: w, height: row - 30 }}>
            <div style={{ position: "absolute", left: 0, top: 0, width: labelW - 30, height: row - 30, display: "flex", alignItems: "center" }}>
              <FitText text={d.label} style={{ ...style, align: "right" }} width={labelW - 30} height={row - 30} />
            </div>
            {/* Value above its bar: a long number with its unit never runs off the frame. */}
            <div style={{ position: "absolute", left: labelW, top: 0, height: (row - 30) * 0.42, display: "flex",
              alignItems: "flex-end", fontFamily: font, fontWeight: 900, fontSize: hot ? 56 : 44, color: ink,
              opacity: clamp01(grow * 2 - 1), whiteSpace: "nowrap" }}>
              {d.shown}{unit === "%" ? "%" : unit ? ` ${unit}` : ""}
            </div>
            <div style={{ position: "absolute", left: labelW, top: (row - 30) * 0.48, height: (row - 30) * 0.48,
              width: Math.max(8, (barMax * d.value) / max) * grow, background: hot ? accent : ink, opacity: hot ? 1 : 0.85,
              border: `6px solid ${ink}`, borderRadius: 14 }} />
          </div>
        );
      })}
      <SourceLine text={slots[`${key}Source`]} style={style} width={w} top={h - 60} />
    </div>
  );
}

// Timeline ------------------------------------------------------------------------------------------------

function TimelineView({ layer, slots, style, accent, assetUrl, elapsed }: Props) {
  const key = layer.slot ?? "event";
  const [, , w, h] = layer.box;
  const events = items(layer, slots);
  if (events.length === 0) return null;
  const t = elapsed ?? 99;
  const ink = style.color ?? "#151515";
  const pitch = Math.min(280, (h - 160) / events.length);
  const top = (h - 90 - pitch * events.length) / 2 + pitch / 2;
  const lineX = 110;
  const each = 0.45;
  const grow = easeInOut(clamp01((t - 0.1) / (each * events.length)));
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <svg width={w} height={h} style={{ position: "absolute", left: 0, top: 0 }}>
        <line x1={lineX} x2={lineX} y1={top} y2={top + (events.length - 1) * pitch * grow} stroke={ink} strokeWidth={10} strokeLinecap="round" />
      </svg>
      {events.map((e, k) => {
        const on = easeOutCubic(clamp01((t - 0.1 - each * k) / 0.5));
        const last = k === events.length - 1;
        const icon = e.get("Icon");
        return (
          <div key={e.i} style={{ position: "absolute", left: 0, top: top + k * pitch - pitch / 2, width: w, height: pitch,
            opacity: on, transform: `translateX(${(1 - on) * 60}px)` }}>
            <div style={{ position: "absolute", left: lineX - 34, top: pitch / 2 - 34, width: 68, height: 68, borderRadius: "50%",
              background: last ? accent : "#FFFFFF", border: `9px solid ${ink}`, transform: `scale(${last ? 0.8 + 0.2 * easeOutBack(on) : 1})`,
              display: "grid", placeItems: "center", overflow: "hidden" }}>
              {icon?.startsWith("components/") && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={assetUrl(icon)} alt="" style={{ width: 34, height: 34 }} />
              )}
            </div>
            <div style={{ position: "absolute", left: lineX + 70, top: pitch / 2 - 78, fontFamily: fontStack(style.font),
              fontWeight: 900, fontSize: 52, color: ink, background: last ? accent : "transparent", padding: "0 12px", borderRadius: 8 }}>
              {e.get("Date")}
            </div>
            <div style={{ position: "absolute", left: lineX + 82, top: pitch / 2 - 6, width: w - lineX - 120, height: pitch / 2 }}>
              <FitText text={e.label} style={{ ...style, align: "left" }} width={w - lineX - 120} height={pitch / 2} />
            </div>
          </div>
        );
      })}
      <SourceLine text={slots[`${key}Source`]} style={style} width={w} top={h - 60} />
    </div>
  );
}

// Diagram -------------------------------------------------------------------------------------------------

/**
 * Layered layout: each node sits one layer below its deepest parent (back edges of a cycle are ignored for
 * layering and drawn as a curve on the side); a layer's nodes are ordered by their parents' positions.
 * ponytail: hand layout is fine up to the 6 nodes a scene allows; switch to ELK.js if diagrams grow past ~8.
 */
export function layout(n: number[], edges: [number, number][]) {
  const order = new Map(n.map((id, k) => [id, k]));
  const forward = edges.filter(([a, b]) => order.get(a)! < order.get(b)!);
  const layer = new Map(n.map((id) => [id, 0]));
  for (const id of n) for (const [a, b] of forward) if (a === id) layer.set(b, Math.max(layer.get(b)!, layer.get(a)! + 1));
  const layers: number[][] = [];
  for (const id of n) (layers[layer.get(id)!] ??= []).push(id);
  const x = new Map<number, number>();
  layers.forEach((ids, depth) => {
    if (depth > 0) {
      const bary = (id: number) => {
        const parents = forward.filter(([, b]) => b === id).map(([a]) => x.get(a) ?? 0.5);
        return parents.length ? parents.reduce((s, v) => s + v, 0) / parents.length : 0.5;
      };
      ids.sort((a, b) => bary(a) - bary(b));
    }
    ids.forEach((id, k) => x.set(id, (k + 1) / (ids.length + 1)));
  });
  return { x, layer, depth: layers.length };
}

function DiagramView({ layer, slots, style, accent, assetUrl, elapsed }: Props) {
  const key = layer.slot ?? "part";
  const [, , w, h] = layer.box;
  const nodes = items(layer, slots);
  if (nodes.length === 0) return null;
  const ids = nodes.map((nd) => nd.i);
  const edges = (slots[`${key}Edges`] ?? "").split(",").map((p) => p.split(">").map(Number) as [number, number])
    .filter(([a, b]) => ids.includes(a) && ids.includes(b));
  const { x, layer: depthOf, depth } = layout(ids, edges);
  const t = elapsed ?? 99;
  const ink = style.color ?? "#151515";
  const R = depth >= 4 ? 68 : 92;
  const rowH = (h - 2 * R - 120) / Math.max(1, depth - 1);
  const pos = (id: number) => ({ cx: 60 + (w - 120) * x.get(id)!, cy: R + 30 + (depth === 1 ? (h - 2 * R) / 2 : depthOf.get(id)! * rowH) });
  const nodeAt = (k: number) => 0.15 + 0.3 * k;
  const edgesFrom = 0.15 + 0.3 * nodes.length;
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <svg width={w} height={h} style={{ position: "absolute", left: 0, top: 0 }}>
        <defs>
          <marker id="anm-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="4" markerHeight="4" orient="auto">
            <path d="M0,0 L10,5 L0,10 Z" fill={ink} />
          </marker>
        </defs>
        {edges.map(([a, b], k) => {
          const p = pos(a), q = pos(b);
          const back = depthOf.get(b)! <= depthOf.get(a)!;
          const dx = q.cx - p.cx, dy = q.cy - p.cy, len = Math.hypot(dx, dy) || 1;
          // Arrows going down leave from under the node's label.
          const sx = p.cx + (dx / len) * (R + 10), sy = p.cy + (dy / len) * (R + 10) + (dy > 0 ? 80 : 0);
          const ex = q.cx - (dx / len) * (R + 24), ey = q.cy - (dy / len) * (R + 24);
          // A back edge bows out to the side so it doesn't cross the nodes in between.
          const side = (p.cx + q.cx) / 2 > w / 2 ? 1 : -1;
          const d = back
            ? `M ${p.cx + side * R} ${p.cy} C ${p.cx + side * 2.6 * R} ${p.cy}, ${q.cx + side * 2.6 * R} ${q.cy}, ${q.cx + side * (R + 22)} ${q.cy}`
            : `M ${sx} ${sy} L ${ex} ${ey}`;
          const draw = easeInOut(clamp01((t - edgesFrom - 0.25 * k) / 0.5));
          return <path key={k} d={d} fill="none" stroke={ink} strokeWidth={10} strokeLinecap="round" pathLength={1}
            strokeDasharray={1} strokeDashoffset={1 - draw} markerEnd={draw > 0.95 ? "url(#anm-arrow)" : undefined} />;
        })}
      </svg>
      {nodes.map((nd, k) => {
        const { cx, cy } = pos(nd.i);
        const on = easeOutBack(clamp01((t - nodeAt(k)) / 0.45));
        const icon = nd.get("Icon");
        return (
          <div key={nd.i} style={{ position: "absolute", left: cx - 170, top: cy - R, width: 340, height: 2 * R + 90,
            transformOrigin: `170px ${R}px`,
            transform: `scale(${Math.max(0, on)})`, opacity: clamp01(on * 2) }}>
            <div style={{ margin: "0 auto", width: 2 * R, height: 2 * R, borderRadius: "50%", border: `10px solid ${ink}`,
              background: k === 0 ? accent : "#FFFFFF", display: "grid", placeItems: "center" }}>
              {icon?.startsWith("components/") ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={assetUrl(icon)} alt="" style={{ width: R, height: R }} />
              ) : (
                <span style={{ fontFamily: fontStack(style.font), fontWeight: 900, fontSize: 64, color: ink }}>{nd.i}</span>
              )}
            </div>
            <div style={{ width: 340, height: 80, marginTop: 8 }}>
              <FitText text={nd.label} style={{ ...style, align: "center", size: Math.min(style.size ?? 48, 46) }} width={340} height={80} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

// Map -----------------------------------------------------------------------------------------------------

const INDIA = indiaGeo as unknown as FeatureCollection;
const WORLD = worldGeo as unknown as FeatureCollection;

function MapView({ layer, slots, style, accent, elapsed }: Props) {
  const key = layer.slot ?? "place";
  const [, , w, h] = layer.box;
  const places = items(layer, slots).map((p) => ({ ...p, at: (p.get("At") ?? "").split(",").map(Number) }))
    .filter((p) => p.at.length === 2 && p.at.every(Number.isFinite));
  if (places.length === 0) return null;
  const t = elapsed ?? 99;
  const ink = style.color ?? "#151515";
  const india = slots[`${key}Focus`] !== "world";
  const geo = india ? INDIA : WORLD;
  const mapH = h - 40;
  const home = geo.features.find((f) => f.properties?.iso === "IND") as Feature;
  const projection = india
    ? geoMercator().fitExtent([[30, 30], [w - 30, mapH - 30]], home)
    : geoEqualEarth().fitExtent([[10, mapH * 0.2], [w - 10, mapH * 0.8]], WORLD);
  const path = geoPath(projection);
  const zoom = 1 + 0.04 * easeInOut(clamp01(t / 6)); // slow push-in
  const font = fontStack(style.font);
  const halo = /^(#f|#e|white|rgba?\(2)/i.test(ink) ? "#000000" : "#FFFFFF"; // keeps labels readable over borders
  return (
    <div style={{ position: "absolute", inset: 0, opacity: easeOutCubic(clamp01(t / 0.5)) }}>
      <svg width={w} height={mapH} style={{ position: "absolute", left: 0, top: 0, transform: `scale(${zoom})` }}>
        {geo.features.map((f, k) => {
          const isIndia = f.properties?.iso === "IND";
          return <path key={k} d={path(f) ?? ""} fill={ink} fillOpacity={isIndia ? 0.2 : 0.07}
            stroke={ink} strokeOpacity={isIndia ? 0.9 : 0.3} strokeWidth={isIndia ? 4 : 2} strokeLinejoin="round" />;
        })}
        {places.map((p, k) => {
          const [px, py] = projection([p.at[1], p.at[0]]) ?? [0, 0];
          const on = easeOutBack(clamp01((t - 0.5 - 0.4 * k) / 0.45));
          const right = px < w * 0.62;
          return (
            <g key={p.i} transform={`translate(${px} ${py}) scale(${Math.max(0, on)})`}>
              <circle r={48} fill={accent} fillOpacity={0.35} />
              <circle r={20} fill={accent} stroke={ink} strokeWidth={7} />
              <text x={right ? 40 : -40} y={14} textAnchor={right ? "start" : "end"} fontFamily={font} fontWeight={900}
                fontSize={52} fill={ink} stroke={halo} strokeWidth={12} strokeLinejoin="round" paintOrder="stroke">
                {p.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
