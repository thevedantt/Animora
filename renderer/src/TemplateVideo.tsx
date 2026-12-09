import { AbsoluteFill, Audio, Sequence, continueRender, delayRender, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { wipe } from "@remotion/transitions/wipe";
import { useEffect, useState } from "react";
// The same component the website uses for previews, so the video matches what the user saw.
import { SceneRenderer } from "../../frontend/src/features/video-templates/SceneRenderer";
import type { ScriptContent, TemplateData } from "../../frontend/src/features/video-templates/types";

export type VideoProps = { template: TemplateData; script: ScriptContent };

// Shorter than the silence after each narration clip (0.5 s), so a transition never cuts off a word.
export const TRANSITION_FRAMES = 10;
const CAMERA_PUSH = 0.07; // the frame slowly zooms in by 7% over each scene
const MUSIC_UNDER_SPEECH = 0.12;
const MUSIC_BETWEEN = 0.3;

// Cycled so two cuts in a row never look the same. A crossfade between two scenes with the same
// layout double-exposes their text, so those cuts use only the moving transitions.
const TRANSITIONS = [
  () => slide({ direction: "from-bottom" }),
  () => wipe({ direction: "from-left" }),
  () => fade(),
  () => slide({ direction: "from-right" }),
];
const MOVING = [TRANSITIONS[0], TRANSITIONS[3]];

const hasFlow = (template: TemplateData, type: string) => !!template.scenes[type]?.layers.some((l) => l.kind === "flow");

function transitionFor(script: ScriptContent, i: number) {
  const [a, b] = [script.scenes[i - 1].type, script.scenes[i].type];
  return a === b ? MOVING[i % MOVING.length]() : TRANSITIONS[(i - 1) % TRANSITIONS.length]();
}

export function sceneFrames(script: ScriptContent, fps: number): number[] {
  return script.scenes.map((s) => Math.max(TRANSITION_FRAMES + 1, Math.round(s.duration * fps)));
}

/** Runs of scene indexes shown as one clip: consecutive flow scenes share one diagram, with no cut between. */
export function groups(template: TemplateData, script: ScriptContent): number[][] {
  const out: number[][] = [];
  script.scenes.forEach((s, i) => {
    const prev = out[out.length - 1];
    if (prev && script.scenes[i - 1].type === s.type && hasFlow(template, s.type)) prev.push(i);
    else out.push([i]);
  });
  return out;
}

/** Frames of transition overlap before each scene: one transition per cut, none inside a flow run. */
function cutsBefore(template: TemplateData, script: ScriptContent): number[] {
  const firsts = new Set(groups(template, script).map((g) => g[0]));
  return script.scenes.map((_, i) => (i > 0 && firsts.has(i) ? TRANSITION_FRAMES : 0));
}

/** Where each scene starts in the video. Mirrors video_seconds() in backend/app/services/narration.py. */
function sceneStarts(template: TemplateData, script: ScriptContent, fps: number): number[] {
  const frames = sceneFrames(script, fps);
  const cuts = cutsBefore(template, script);
  const starts: number[] = [];
  frames.forEach((_, i) => starts.push(i === 0 ? 0 : starts[i - 1] + frames[i - 1] - cuts[i]));
  return starts;
}

export function totalFrames(template: TemplateData, script: ScriptContent, fps: number): number {
  const frames = sceneFrames(script, fps);
  const starts = sceneStarts(template, script, fps);
  return Math.max(1, starts[starts.length - 1] + frames[frames.length - 1]);
}

/** The captions of one scene, drawn above the transitions so they hard-cut instead of overlapping. */
function CaptionClip({ template, scene, templateId, offset, language }: { template: TemplateData; scene: ScriptContent["scenes"][number]; templateId: string; offset: number; language?: string }) {
  const frame = useCurrentFrame() + offset; // frames since the scene itself started
  const { fps, width } = useVideoConfig();
  return (
    <AbsoluteFill>
      <SceneRenderer template={template} scene={scene} width={width} animate={false} elapsed={frame / fps}
        layers="captions" language={language} assetUrl={(p) => staticFile(`${templateId}/${p}`)} />
    </AbsoluteFill>
  );
}

type Scene = ScriptContent["scenes"][number];

/**
 * One clip of the video: a single scene, or a run of flow scenes. A run keeps one diagram mounted and only
 * swaps the step (lit node, tag, headline), so the steps read as one continuous diagram.
 */
function GroupClip({ template, scenes, frames, templateId, language }: { template: TemplateData; scenes: Scene[]; frames: number[]; templateId: string; language?: string }) {
  const frame = useCurrentFrame(); // relative to the clip's start
  const offsets = frames.map((_, k) => frames.slice(0, k).reduce((a, b) => a + b, 0));
  let k = 0;
  while (k + 1 < scenes.length && frame >= offsets[k + 1]) k++;
  return (
    <>
      <SceneClip template={template} scene={scenes[k]} templateId={templateId} frames={frames[k]} frame={frame - offsets[k]} language={language} />
      {scenes.map((s, j) => s.audio && (
        <Sequence key={j} from={offsets[j]} durationInFrames={frames[j]} layout="none">
          <Audio src={s.audio} />
        </Sequence>
      ))}
    </>
  );
}

function SceneClip({ template, scene, templateId, frames, frame, language }: { template: TemplateData; scene: Scene; templateId: string; frames: number; frame: number; language?: string }) {
  const { fps, width } = useVideoConfig();
  // Flow scenes move their own camera; a push on top would jump at each match cut.
  const zoom = hasFlow(template, scene.type) ? 1 : 1 + CAMERA_PUSH * (frame / frames);
  return (
    <AbsoluteFill style={{ transform: `scale(${zoom})`, transformOrigin: "50% 45%" }}>
      <SceneRenderer
        template={template}
        scene={scene}
        width={width}
        animate={false}
        elapsed={frame / fps}
        layers="no-captions"
        language={language}
        assetUrl={(p) => staticFile(`${templateId}/${p}`)}
      />
    </AbsoluteFill>
  );
}

/** Background music: ducked under the voice, louder between scenes, faded in and out. */
function MusicBed({ src, starts, frames, total }: { src: string; starts: number[]; frames: number[]; total: number }) {
  const { fps } = useVideoConfig();
  const pad = Math.round(0.5 * fps);
  return (
    <Audio
      src={src}
      loop
      volume={(f) => {
        const speaking = starts.some((s, i) => f >= s && f < s + frames[i] - pad);
        const level = speaking ? MUSIC_UNDER_SPEECH : MUSIC_BETWEEN;
        const fadeIn = interpolate(f, [0, fps], [0, 1], { extrapolateRight: "clamp" });
        const fadeOut = interpolate(f, [total - 1.5 * fps, total], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return level * fadeIn * fadeOut;
      }}
    />
  );
}

export function TemplateVideo({ template, script }: VideoProps) {
  const { fps } = useVideoConfig();
  const [handle] = useState(() => delayRender("Loading template fonts"));
  // Fonts must be ready before the first frame is measured, or text is laid out with the fallback font.
  useEffect(() => {
    document.fonts.ready.then(() => continueRender(handle));
  }, [handle]);

  const frames = sceneFrames(script, fps);
  const starts = sceneStarts(template, script, fps);
  const cuts = cutsBefore(template, script);
  const total = totalFrames(template, script, fps);
  const music = template.manifest.music;

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <TransitionSeries>
        {groups(template, script).flatMap((g) => {
          const i = g[0];
          const items = [];
          if (i > 0) {
            items.push(
              <TransitionSeries.Transition
                key={`t${i}`}
                presentation={transitionFor(script, i)}
                timing={linearTiming({ durationInFrames: TRANSITION_FRAMES })}
              />,
            );
          }
          items.push(
            <TransitionSeries.Sequence key={`s${i}`} durationInFrames={g.reduce((a, j) => a + frames[j], 0)}>
              <GroupClip template={template} scenes={g.map((j) => script.scenes[j])} frames={g.map((j) => frames[j])}
                templateId={script.templateId} language={script.language} />
            </TransitionSeries.Sequence>,
          );
          return items;
        })}
      </TransitionSeries>
      {script.scenes.map((scene, i) => {
        // Each scene's captions run from the middle of the cut into it to the middle of the cut out of it.
        const from = i === 0 ? 0 : starts[i] + cuts[i] / 2;
        const to = i === script.scenes.length - 1 ? total : starts[i + 1] + cuts[i + 1] / 2;
        return (
          <Sequence key={`c${i}`} from={from} durationInFrames={Math.max(1, to - from)}>
            <CaptionClip template={template} scene={scene} templateId={script.templateId} offset={from - starts[i]} language={script.language} />
          </Sequence>
        );
      })}
      {music && <MusicBed src={staticFile(`${script.templateId}/${music}`)} starts={starts} frames={frames} total={total} />}
    </AbsoluteFill>
  );
}
