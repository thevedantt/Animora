// Renders one template script to MP4. Called by the backend:
//   node render.mjs <script.json> <output.mp4> [audio-dir]
//   node render.mjs --segments <script.json> <jobs.json>
// The second form renders frame ranges of the same video, muted, one MP4 per job
// (jobs.json: [{ "start": first frame, "end": last frame + 1, "out": path }]). The backend joins them.
// The script JSON is the template script (ScriptContent) written by the backend.
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, statSync, cpSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";

const here = dirname(fileURLToPath(import.meta.url));
const templatesDir = resolve(process.env.TEMPLATES_DIR ?? join(here, "..", "templates"));
const sharedDir = join(here, "..", "frontend", "src", "features", "video-templates");
const cacheRoot = join(here, ".cache");

// Every file that goes into the bundle. A change to any of them makes a new bundle.
function filesUnder(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return e.name === "node_modules" || e.name === ".cache" ? [] : filesUnder(p);
    return [p];
  });
}

function bundleKey() {
  const hash = createHash("sha256");
  for (const file of [...filesUnder(join(here, "src")), ...filesUnder(sharedDir), ...filesUnder(templatesDir)].sort()) {
    hash.update(file).update(readFileSync(file));
  }
  return hash.digest("hex").slice(0, 16);
}

// Builds the Remotion bundle once per content hash. Concurrent builds are safe: each writes to its own
// temp folder and the first rename wins.
async function ensureBundle() {
  const dir = join(cacheRoot, bundleKey());
  if (existsSync(join(dir, "index.html"))) return dir;

  const publicDir = mkdtempSync(join(tmpdir(), "animora-public-"));
  cpSync(templatesDir, publicDir, { recursive: true }); // staticFile("template1/...") resolves inside the pack
  const tmpOut = `${dir}.tmp-${process.pid}`;
  try {
    await bundle({ entryPoint: join(here, "src", "index.tsx"), publicDir, outDir: tmpOut, onProgress: () => {} });
    try {
      renameSync(tmpOut, dir);
    } catch (err) {
      if (!existsSync(join(dir, "index.html"))) throw err; // someone else finished first: use theirs
      rmSync(tmpOut, { recursive: true, force: true });
    }
  } finally {
    rmSync(publicDir, { recursive: true, force: true });
  }
  // Keep only the current bundle so the cache does not grow with every template edit.
  for (const old of existsSync(cacheRoot) ? readdirSync(cacheRoot) : []) {
    if (old !== basename(dir) && !old.includes(".tmp-")) rmSync(join(cacheRoot, old), { recursive: true, force: true });
  }
  return dir;
}

function loadTemplate(templateId) {
  const root = join(templatesDir, templateId);
  const manifest = JSON.parse(readFileSync(join(root, "manifest.json"), "utf8"));
  const scenes = {};
  for (const file of readdirSync(join(root, "scenes"))) {
    if (!file.endsWith(".json")) continue;
    const def = JSON.parse(readFileSync(join(root, "scenes", file), "utf8"));
    scenes[def.type] = def;
  }
  return { manifest, scenes };
}

const segmentMode = process.argv[2] === "--segments";
const [scriptPath, outputPath, audioDir] = process.argv.slice(segmentMode ? 3 : 2);
if (!scriptPath || !outputPath) {
  console.error("usage: node render.mjs <script.json> <output.mp4> [audio-dir]");
  process.exit(2);
}

const script = JSON.parse(readFileSync(scriptPath, "utf8"));
// Narration goes in as data URLs, so the cached bundle never has to change per video.
for (const scene of script.scenes) {
  if (segmentMode) delete scene.audio; // segments are muted; the backend builds the audio track
  if (!scene.audio || !audioDir) continue;
  const file = join(audioDir, basename(scene.audio));
  if (existsSync(file)) scene.audio = `data:audio/mpeg;base64,${readFileSync(file).toString("base64")}`;
  else delete scene.audio;
}
// GPU drawing ("angle") renders about 2x faster than Chrome's software default on Windows (measured 23 s -> 11 s
// for 10 s of video). Servers without a GPU keep Remotion's default; RENDER_GL overrides either way.
const FAST = { chromiumOptions: { gl: process.env.RENDER_GL || (process.platform === "win32" ? "angle" : null) } };
const inputProps = { script, template: loadTemplate(script.templateId) };

const serveUrl = await ensureBundle();
const composition = await selectComposition({ serveUrl, id: "Video", inputProps });

if (segmentMode) {
  const jobs = JSON.parse(readFileSync(outputPath, "utf8"));
  const browser = await openBrowser("chrome", { chromiumOptions: FAST.chromiumOptions }); // one browser for every segment
  try {
    for (const job of jobs) {
      await renderMedia({
        composition,
        serveUrl,
        codec: "h264",
        muted: true,
        frameRange: [job.start, job.end - 1],
        outputLocation: job.out,
        inputProps,
        overwrite: true,
        puppeteerInstance: browser,
        ...FAST,
        logLevel: "error",
      });
      console.log(job.out);
    }
  } finally {
    await browser.close({ silent: true });
  }
  process.exit(0);
}

await renderMedia({
  composition,
  serveUrl,
  codec: "h264",
  outputLocation: outputPath,
  inputProps,
  overwrite: true,
  ...FAST,
  logLevel: "error",
});
console.log(outputPath);
