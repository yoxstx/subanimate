# SUBANIMATIONS

A working, self-contained Roblox video studio: a Roblox Studio plugin plus a
local web studio that turns a prompt or a pasted script into a finished
1080 × 1920 MP4 with neural narration, word-by-word captions, music and sound.

It runs locally on your computer, and the same project can run online as a
Cloudflare Worker (static site) + Python render backend. There is no
subscription and **no API key required**. See `DEPLOY.md` for the online setup.

## Quick start

1. Install Python 3.10 or newer.
2. Double-click **`Start SUBANIMATIONS.bat`** (or run the commands below).

```powershell
cd roshot-clone
python -m pip install -r requirements.txt
python run.py
```

The site opens at <http://127.0.0.1:4173/>.

## Is anything paid?

No. SUBANIMATIONS is in **free beta**:

- unlimited renders
- all 19 voices
- no watermark
- no credits, no card, no trial clock
- every prompt, script edit, download and account feature unlocked

The credit/pack code is still in the project for later, but it is switched off
by `FREE_MODE` in `server/config.py`. Set `SUBANIMATIONS_FREE=0` in `.env` only if you
want to test the paid rules.

## What it actually does

The plugin does **not** screen-record Roblox gameplay. It is a film studio:

1. You describe the video (or paste a script).
2. SUBANIMATIONS writes a short story with a cast, location, object and shot list.
3. Microsoft Edge neural TTS records each line locally (free, no key). Every
   speaker gets a distinct voice and every line plays in its own slot, so two
   narrators or characters never talk at the same time.
4. Pick how to film it:
   - **Film it** — Python/Pillow draws every scene at 1350 × 2400, then ffmpeg
     animates, captions, scores and encodes a 1080 × 1920 / 30 fps MP4.
   - **Build set → Record 3D** (Studio plugin) — the plugin builds a real 3D
     set in `workspace.SubAnimationsStudio` with rigged cast, props and camera
     angles, records the viewport with Roblox's `StudioCaptureService`, uploads
     the frames, and the server adds narration, music, title cards and captions.
5. The finished video appears in your account (and in the plugin) with a
   six-character code. Open **Edit** on the site to trim/split clips, change
   subtitles, add audio and export a new MP4, or download it free.

The 2D art is original procedural art (gradients, blocky characters, props,
lighting) — nothing is scraped from Roblox. The 3D studio builds its own
scenery and characters from Roblox primitives.

## Roblox Studio plugin

`plugin/SubAnimations.rbxmx` is a real plugin model file.

1. Download it from the site (**Install free**) or open
   `plugin/SubAnimations.rbxmx`.
2. In Studio: **Plugins → Plugins Folder**, copy the file in, restart Studio.
   (Or right-click the `.rbxmx` and **Save to Roblox**.)
3. **Game Settings → Security → Allow HTTP Requests** must be on.
4. Open **Plugins → SUBANIMATIONS**.
5. On the site open **Account → Studio plugin → Create link code**, then paste
   the six-character code into the plugin and press **Link**.

The plugin dock lets you:

- type a prompt, or switch to **My script** and paste a script
- pick a style (mystery, horror, heartfelt, comedy, epic)
- type up to three cast names
- cycle through all voices
- write the story, read it, then **Film it** (2D animated short) or
  **Build set → Record 3D** (real 3D scene filmed in Studio's viewport)
- watch progress with live step text and open/download the finished MP4

The linking code is one-time, expires in 15 minutes and is traded for a
revocable plugin key — the plugin never sees your password. **Record 3D** asks
Studio for screenshot permission the first time (choose Allow) and needs a
Studio build with `StudioCaptureService`; if your Studio does not have it, use
**Film it** or update Studio. **Stop** cancels a recording.

The plugin defaults to the online site
(`https://subanimate.lilbroontheflow.workers.dev`) and automatically falls back
to the local server (`http://127.0.0.1:4173`) when the public API is not
reachable, so it works both online and with `python run.py`. To target a
different domain, change `BASE_DEFAULT` near the top of `plugin/source.lua` (or
store `subanimations_base` in Studio) and rebuild with `python plugin/build.py`.

## Prompt controls

Plain language works. You can also add directive lines:

```text
Style: horror
Cast: Emma, Noah, Luna
Setting: basement
A girl finds a door under the stairs that was not there yesterday.
```

- **Style** (or Genre/Vibe): `mystery`, `horror`, `heartfelt`, `comedy`, `epic`
- **Cast** (or Characters/Starring): up to three names, comma separated
- **Setting** (or Location): street, bedroom, basement, bus, school, classroom,
  forest, hospital, diner, space, beach, cabin, attic

For **My script**, write one line per beat. `Name: line` makes that character
speak it; plain lines are narration. All words are kept.

## API keys

There are **no required keys**. The defaults are entirely local/free:

| Service | Key | Notes |
| --- | --- | --- |
| Narration | none | `edge-tts` uses Microsoft's free Edge neural voices |
| Story writing | none | local template engine, no LLM |
| Music | none | generated with numpy |
| Rendering | none | bundled ffmpeg + Pillow |
| Payments | none | off in free beta |
| Roblox | none | plugin talks to your local server |

**Optional:** set `ELEVENLABS_API_KEY` in `.env` to route `adam-classic` and
`adam-deeper` through ElevenLabs. Without it those voices automatically use the
free Edge voices. Copy `.env.example` to `.env` to configure anything.

## Files

| Path | Purpose |
| --- | --- |
| `index.html` | Landing page + live demo + account/editor/install dialogs |
| `styles.css` | All site styles, desktop and mobile |
| `main.js` | API client: demo, stories, jobs, editor, account, linking |
| `worker.js` / `wrangler.jsonc` | Cloudflare Worker: static site + `/api`, `/media`, `/v` proxy to the backend |
| `.assetsignore` | Keeps server code, data, DB, secrets and docs out of public assets |
| `server/app.py` | Flask routes, worker, auth, editor, Studio capture sessions |
| `server/story.py` | Prompt→script engine, cast/style directives, script parser |
| `server/voices.py` | 19-voice catalog, per-speaker variants, Edge TTS + optional ElevenLabs |
| `server/scenes.py` | Procedural backgrounds, characters, props, cards |
| `server/render.py` | TTS → shots → ffmpeg → captions → mix; Studio frame capture render |
| `server/editor.py` | Editor project, timeline, captions, audio, export |
| `server/music.py` | Generated score and sound design |
| `server/db.py` | SQLite schema and helpers |
| `server/auth.py` | Guest accounts, signup/login validation, plugin bearer tokens |
| `plugin/source.lua` | Studio dock widget + 3D animation studio + capture engine |
| `plugin/SubAnimations.rbxmx` | Built, installable plugin |
| `legal/` | Terms, privacy, refunds, press, 404 page |
| `tools/bin/` | Bundled ffmpeg/ffprobe |

## Rendering notes

- Output: 1080 × 1920, 30 fps, H.264 + AAC.
- A normal render takes roughly 3–4 minutes on a laptop; `fast: true` in the
  API uses a quicker encoder but the same timing and art.
- Scene plates render at 1350 × 2400 for ken-burns headroom.
- Captions are burned with libass and time-locked to Edge TTS word boundaries.
- Renders are saved to `data/videos/<CODE>/` with `final.mp4` (captioned),
  `clean.mp4` (caption-free master for the editor), `stems/voice.wav`,
  `stems/music.wav`, `timeline.json`, `captions.json`, `poster.jpg`,
  `meta.json` and `story.json`.
- Studio 3D recordings upload 6 fps frames (432 × 768) to `/api/plugin/studio/*`;
  the server holds the last frame, scales/crops to 1080 × 1920 at 30 fps and
  cuts narration, music, intro/outro cards and captions on top.
- The first request for a voice sample takes ~2 seconds and is cached in
  `data/tts/samples/`.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Plugin says it cannot reach SUBANIMATIONS | Start `Start SUBANIMATIONS.bat`; turn on **Allow HTTP Requests** |
| No sound in a video | Re-render; check `data/videos/<CODE>/meta.json` has audio |
| Record 3D says StudioCaptureService is missing | Update Roblox Studio, or use **Film it** |
| Record 3D shows black/empty frames | Keep the Studio window visible while it records; press Allow on the screenshot prompt |
| Two voices seem to overlap in an old video | That video was rendered before the fix; render it again |
| Voice sample fails | Needs internet for Edge TTS; retry once |
| `python` not found | Install Python and tick "Add to PATH" |
| Port already in use | Set `SUBANIMATIONS_PORT=4174` in `.env` and restart |
| Plugin on another PC | Set `SUBANIMATIONS_HOST=0.0.0.0` and use the PC's LAN address |

## Legal

SUBANIMATIONS is an independent tool, not the official Roblox site. It is not
affiliated with, endorsed by, or sponsored by Roblox Corporation. Roblox and
Roblox Studio are trademarks of Roblox Corporation. The procedural art, story
engine, voices and code here are original.
