# Video templates

Each folder here is one template. A template is **data only**: the design (backgrounds, components, fonts, layout) is fixed, and the AI writes the content into named **slots**. Adding a template needs no code changes.

```text
templates/template1/
├── manifest.json          name, canvas size, fonts, text styles, scene list, rules, AI tone
├── scenes/<type>.json     one layout per scene type: a list of layers, bottom to top
├── backgrounds/*.svg      fixed full-frame backgrounds
├── components/*.svg       fixed pieces (globe, board, character poses); also used as image fallbacks
├── fonts/*                font files referenced by manifest.json
├── preview.png            thumbnail for the template picker
└── sample-content.json    example script, used by GET /templates/template1/sample
```

## Layers

Every layer has a `kind` and a `box`: `[x, y, width, height]` on the canvas (1080×1920).

| Layer | Fixed (same in every video) | Slot (filled by the AI) |
|---|---|---|
| `image` | `"src": "backgrounds/cover.svg"` | `"slot": "visual"`: the AI gives a search keyword. A URL is shown if one is set later by an image provider; otherwise `fallback` is shown |
| `text` | `"text": "An Animora story"` | `"slot": "headline", "maxChars": 22, "hint": "..."` |
| `rect` | `"fill": "#E3241B"` | not allowed |
| `image` with `choices` | | `"slot": "pose", "choices": {"pointing": "components/character/pointing.svg", ...}`: the AI picks one name (for example the character's pose). The first entry is the default, used when the AI gives none or an unknown one |
| `caption` | shows the scene's narration a few words at a time, current word highlighted; `"maxWords": 3` | not a slot: it comes from the narration |

Text options:

- `style`: a name from `manifest.json` → `styles` (font, size, minSize, colour, alignment and so on). Text starts at `size` and shrinks toward `minSize` until it fits its box.
- `highlight`: marks some words of the text, for example `{ "slot": "captionHighlight", "maxChars": 28 }`. The AI must copy those words exactly from the text. The look comes from the `highlight` style in the manifest, or from `"style"` inside the highlight.
- Line breaks the AI writes (`\n`) are kept, so a board can hold a short list.
- `optional: true`: the AI may leave it out.
- `enter` and `delay`: animation preset (`fade`, `slide-up`, `zoom-in`, `pop`) and start time in seconds.

`maxChars` and `hint` are sent to Gemini, so write the hint as an instruction with an example.

## Make a new template

1. Copy `template1` to `template2` and set `"id": "template2"` in its manifest. The id must match the folder name.
2. Replace the SVGs in `backgrounds/` and `components/` with your design. Export them at 1080×1920 (backgrounds) from Figma or any other tool.
3. Edit `scenes/*.json`: move the slot boxes to where the text goes in your design (read the x, y, width and height from your design tool).
4. Edit `manifest.json`: the `styles`, the `scenes` list, the `rules` and the `prompt` (the tone for the AI).
5. Check it: `cd backend && python -m pytest tests/test_video_templates.py`. A broken pack is skipped at startup and the reason is logged.

Current packs: `template1` (Informational, red and black news) and `template2` (Learning, whiteboard explainer with a guide character).

Fonts in both packs are Inter (SIL Open Font License), free to bundle.
