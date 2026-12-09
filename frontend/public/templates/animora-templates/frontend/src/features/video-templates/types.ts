// Mirrors backend/app/video_templates/models.py. Template packs are data only.

export type Box = [x: number, y: number, width: number, height: number];

export type TextStyle = {
  font?: string;
  weight?: number;
  size?: number;
  minSize?: number;
  color?: string;
  background?: string;
  border?: string;
  lineHeight?: number;
  letterSpacing?: number; // em
  align?: "left" | "center" | "right";
  transform?: "none" | "uppercase" | "lowercase";
  paddingX?: number;
};

export type Enter = "none" | "fade" | "slide-up" | "zoom-in" | "pop";

export type Layer = {
  kind: "image" | "text" | "rect" | "caption";
  box: Box;
  src?: string | null;
  text?: string | null;
  fill?: string | null;
  slot?: string | null;
  maxChars?: number | null;
  hint?: string;
  optional?: boolean;
  fallback?: string | null;
  highlight?: { slot: string; maxChars: number; hint?: string; style?: string | null } | null;
  /** Image slot where the AI picks a named asset, e.g. a character pose. First entry is the default. */
  choices?: Record<string, string> | null;
  /** Caption layer: how many narration words are on screen at once. */
  maxWords?: number;
  style?: string | null;
  enter?: Enter;
  delay?: number;
};

export type SceneDef = {
  type: string;
  purpose?: string;
  duration: { min: number; max: number };
  layers: Layer[];
};

export type Manifest = {
  id: string;
  version: number;
  name: string;
  description: string;
  canvas: { width: number; height: number; fps: number };
  fonts: { family: string; src: string; weight: number }[];
  styles: Record<string, TextStyle>;
  scenes: string[];
  rules: { minScenes: number; maxScenes: number; first?: string | null; last?: string | null };
  prompt?: string;
  preview?: string | null;
};

/** GET /api/v1/templates/{id} */
export type TemplateData = {
  manifest: Manifest;
  scenes: Record<string, SceneDef>;
};

/** One scene of a script returned by the AI (after backend validation). */
export type SceneContent = {
  type: string;
  duration: number;
  narration: string;
  slots: Record<string, string>;
};

export type ScriptContent = {
  templateId: string;
  templateVersion?: number;
  title: string;
  scenes: SceneContent[];
};
