"use client";

// Shows every scene of a script as a row of frames, e.g. on the project page.
//
//   const [tpl, setTpl] = useState<TemplateData>();
//   useEffect(() => { getTemplate(script.templateId).then(setTpl); }, [script.templateId]);
//   {tpl && <ScriptFrames template={tpl} script={script} assetUrl={templateAssetUrl(tpl.manifest.id)} />}

import { SceneRenderer } from "./SceneRenderer";
import type { ScriptContent, TemplateData } from "./types";

type Props = {
  template: TemplateData;
  script: ScriptContent;
  assetUrl: (path: string) => string;
  frameWidth?: number;
  animate?: boolean;
};

export function ScriptFrames({ template, script, assetUrl, frameWidth = 220, animate = false }: Props) {
  return (
    <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
      {script.scenes.map((scene, i) => (
        <figure key={i} style={{ margin: 0 }}>
          <div style={{ borderRadius: 12, overflow: "hidden" }}>
            <SceneRenderer template={template} scene={scene} assetUrl={assetUrl} width={frameWidth} animate={animate} />
          </div>
          <figcaption style={{ fontSize: 12, opacity: 0.7, marginTop: 6, maxWidth: frameWidth }}>
            {i + 1}. {scene.type} · {scene.duration}s
          </figcaption>
        </figure>
      ))}
    </div>
  );
}
