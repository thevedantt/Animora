import type { ScriptContent, TemplateData } from "./types";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type TemplateSummary = {
  id: string;
  version: number;
  name: string;
  description: string;
  preview: string | null;
  scenes: string[];
};

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API}/api/v1${path}`);
  if (!res.ok) throw new Error(`Request failed (HTTP ${res.status})`);
  return res.json() as Promise<T>;
}

export const listTemplates = () => getJson<TemplateSummary[]>("/templates");
export const getTemplate = (id: string) => getJson<TemplateData>(`/templates/${encodeURIComponent(id)}`);
export const getTemplateSample = (id: string) =>
  getJson<ScriptContent>(`/templates/${encodeURIComponent(id)}/sample`);

/** assetUrl for SceneRenderer: assets are served by the backend. */
export const templateAssetUrl = (id: string) => (path: string) =>
  `${API}/api/v1/templates/${encodeURIComponent(id)}/assets/${path}`;
