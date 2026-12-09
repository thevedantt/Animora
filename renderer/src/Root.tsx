import { Composition, type CalculateMetadataFunction } from "remotion";
import { TemplateVideo, totalFrames, type VideoProps } from "./TemplateVideo";

// Frame count, size and fps come from the script and template, so one composition serves every template.
const calculateMetadata: CalculateMetadataFunction<VideoProps> = ({ props }) => {
  const { manifest } = props.template;
  const fps = manifest.canvas.fps;
  return {
    fps,
    width: manifest.canvas.width,
    height: manifest.canvas.height,
    durationInFrames: totalFrames(props.template, props.script, fps),
  };
};

export const RemotionRoot = () => (
  <Composition
    id="Video"
    component={TemplateVideo}
    calculateMetadata={calculateMetadata}
    durationInFrames={1}
    fps={30}
    width={1080}
    height={1920}
    defaultProps={{ template: { manifest: { id: "", version: 1, name: "", description: "", canvas: { width: 1080, height: 1920, fps: 30 }, fonts: [], styles: {}, scenes: [], rules: { minScenes: 1, maxScenes: 1 } }, scenes: {} }, script: { templateId: "", title: "", scenes: [] } }}
  />
);
