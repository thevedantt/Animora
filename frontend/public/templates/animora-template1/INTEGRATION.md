# Adding template1 to Animora

Copy these folders into the repo root (same layout):

```text
templates/                                   template packs (template1 + README)
backend/app/video_templates/                 loader, Gemini schema and prompt, validator, router
backend/tests/test_video_templates.py
frontend/src/features/video-templates/       SceneRenderer, ScriptFrames, API helpers, types
```

## Backend

1. Mount the router in `app/main.py`:

   ```python
   from app.video_templates.router import router as templates_router
   app.include_router(templates_router, prefix="/api/v1")
   ```

   This adds `GET /api/v1/templates`, `GET /api/v1/templates/{id}`, `/sample` and `/assets/{path}`.

2. Add a `template_id` column to `projects` with an Alembic migration (`String(64)`, not null, server default `'template1'`), and accept it in the create and update schemas. Check it with `registry.get(template_id)`, and return 422 when the result is `None`.

3. In the script generation service, swap the free-form prompt for the template's prompt and schema:

   ```python
   from app.video_templates import registry, build_prompt, build_response_schema, validate_script, ScriptValidationError

   template = registry.get(project.template_id)
   prompt = build_prompt(template, project.topic)
   config = {
       "response_mime_type": "application/json",
       "response_json_schema": build_response_schema(template),
   }
   raw = json.loads(call_gemini(prompt, config))        # your existing call with fallbacks
   try:
       script, warnings = validate_script(template, raw)
   except ScriptValidationError as e:                    # one retry, telling the model what was wrong
       raw = json.loads(call_gemini(prompt + "\n\nFix these problems: " + str(e), config))
       script, warnings = validate_script(template, raw)  # a second failure becomes your 502
   ```

   Save `script` (it includes `templateId` and `templateVersion`) as the script version's content.

   If your google-genai version doesn't accept `response_json_schema`, pass the same dict as `response_schema`. The schema only uses basic types, so it works with either.

4. Optional: `TEMPLATES_DIR` in `.env` changes where packs are read from. The default is `<repo>/templates`.

## Frontend

```tsx
import { getTemplate, templateAssetUrl } from "@/features/video-templates/api";
import { ScriptFrames } from "@/features/video-templates/ScriptFrames";

const tpl = await getTemplate(script.templateId);
<ScriptFrames template={tpl} script={script} assetUrl={templateAssetUrl(tpl.manifest.id)} />
```

For a single large frame with animations, use `<SceneRenderer template={tpl} scene={script.scenes[0]} assetUrl={...} width={360} animate />`. The template picker can use `listTemplates()` and show `templateAssetUrl(t.id)(t.preview)`.

## Later: video rendering

`SceneRenderer` is a plain React component sized to the canvas. The video renderer reuses it: Remotion (one composition per scene, with `animate` driven by the frame), or headless Chrome screenshots joined with ffmpeg.
