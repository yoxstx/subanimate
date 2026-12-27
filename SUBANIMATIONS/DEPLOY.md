# Deploying SUBANIMATIONS

This folder is the complete website + render server. It is a Python/Flask
application with a local render engine, so it needs a host that can run
**Python and ffmpeg**. It is not a static site and will not run on ordinary
cPanel/PHP hosting, Netlify, Vercel static hosting or GitHub Pages.

For local use, keep using `Start SUBANIMATIONS.bat` (or `python run.py`) and open
<http://127.0.0.1:4173/>.

---

## 1. API keys

**None are required.**

- Narration uses Microsoft Edge neural TTS through the free `edge-tts` package.
  The host only needs outbound HTTPS access.
- The two flagship narrators can optionally use ElevenLabs. That path is only
  enabled if you set `ELEVENLABS_API_KEY`. Leave it unset and everything still
  works with the 19 Edge voices.
- `SUBANIMATIONS_SECRET` is a Flask session secret, not an API key. It is
  generated automatically on first run, but you should set it on a host so
  sessions survive redeploys.

There are no payment, database, storage or AI-provider keys in this project.

---

## 2. What the host must provide

| Requirement | Why |
| --- | --- |
| Python 3.10+ (3.12 recommended) | Flask app |
| ffmpeg + ffprobe on `PATH` | Rendering |
| A persistent disk mounted at `/app/data` | SQLite DB, videos, thumbnails |
| Outbound HTTPS | Edge TTS voice generation |
| A long request/worker timeout (10+ min) | Renders take 3–5 minutes |
| HTTPS at the domain | Cookies, plugin tokens, browser downloads |

The included `Dockerfile` installs ffmpeg and Gunicorn, so a Docker host is the
easiest option.

> **Do not run multiple app workers.** The render queue is an in-process thread
> and SQLite is the job store. Keep one Gunicorn worker (the provided commands
> already do this).

---

## 3. Easiest option: Render (Docker + disk)

1. Extract this zip.
2. Put the folder in a GitHub repository (private is fine).
3. In Render: **New → Blueprint**, connect the repository. Render reads
   `render.yaml`.
4. When prompted, set:
   - `SUBANIMATIONS_PUBLIC_URL` = `https://your-service.onrender.com` (or your
     custom domain, no trailing slash)
5. Deploy. The blueprint attaches a 10 GB disk at `/app/data` and generates
   `SUBANIMATIONS_SECRET`.
6. After the first deploy, open `/api/health`; it should return
   `{"ok":true,"service":"subanimations",...}`.
7. Add your custom domain in Render, then update `SUBANIMATIONS_PUBLIC_URL` to
   the final `https://` URL and redeploy.

The free Render plan does not include persistent disks; use a paid instance
type for a working install.

### Railway / Fly.io / other Docker hosts

- Build from the included `Dockerfile`.
- Attach a persistent volume at `/app/data`.
- Set the same environment variables.
- Point the public HTTPS domain at port `8000`.

`Procfile` is included for platforms that run Python buildpacks and provide
ffmpeg, but Docker is the reliable path.

---

## 4. VPS with Docker (cheapest long-term)

On a Linux VPS with Docker installed:

```bash
# from inside this folder
cp .env.example .env
# edit .env and set:
#   SUBANIMATIONS_PUBLIC_URL=https://yourdomain.com
#   SUBANIMATIONS_SECRET=<random value>
docker compose up -d --build
```

Generate a secret with:

```bash
openssl rand -hex 32
```

The site listens on `http://127.0.0.1:8000`. Put Caddy or Nginx in front for
HTTPS. Example Caddyfile:

```caddyfile
yourdomain.com {
    reverse_proxy 127.0.0.1:8000
}
```

Then:

```bash
caddy reload
```

Useful checks:

```bash
docker compose logs -f web
curl http://127.0.0.1:8000/api/health
```

---

## 5. Environment variables

Copy `.env.example` to `.env` for a non-Docker install, or set these in the
host dashboard.

| Variable | Default | Notes |
| --- | --- | --- |
| `SUBANIMATIONS_PUBLIC_URL` | `http://127.0.0.1:4173` | Full public URL used in share pages / OG tags |
| `SUBANIMATIONS_SECRET` | auto-generated | Set explicitly in production |
| `SUBANIMATIONS_FREE` | `1` | Keep `1` for unlimited, no-watermark free mode |
| `SUBANIMATIONS_HOST` | `127.0.0.1` | Use `0.0.0.0` for a plain Python server |
| `SUBANIMATIONS_PORT` | `4173` | Used by `run.py`, not by Gunicorn |
| `SUBANIMATIONS_OPEN` | `1` | Set `0` on servers so no browser is opened |
| `SUBANIMATIONS_DB` | `data/subanimations.db` | Optional custom SQLite path |
| `SUBANIMATIONS_FFMPEG` | bundled / `ffmpeg` | Optional explicit ffmpeg path |
| `SUBANIMATIONS_TTS_CONCURRENCY` | `2` | Parallel Edge TTS requests per render; lower it if voices get throttled |
| `ELEVENLABS_API_KEY` | empty | Optional; not needed |

---

## 6. Point the Roblox Studio plugin at your domain

The plugin defaults to the local server. For a hosted site, edit
`plugin/source.lua`:

```lua
local BASE_DEFAULT = "http://127.0.0.1:4173"
```

Change it to your public URL, for example:

```lua
local BASE_DEFAULT = "https://yourdomain.com"
```

Then rebuild the installable plugin:

```bash
python plugin/build.py
```

Install `plugin/SubAnimations.rbxmx` in Roblox Studio (Plugins tab → Plugins
Folder, or right-click the Toolbox/Explorer and insert from file), and keep
**Game Settings → Security → Allow HTTP Requests** enabled.

You can also override the URL at runtime for advanced setups by storing
`subanimations_base` in the plugin's settings, but rebuilding with your domain
is the normal path.

### Linking your account (no password in Studio)

1. On the site, open **Account → Studio plugin → Create link code**. The
   website is signed in with a cookie; it never shows your password to the
   plugin.
2. You get a one-time 6-character code that expires in 15 minutes. Type it in
   the plugin's **Link account** box.
3. The plugin sends the code to `/api/plugin/connect` and receives its own
   revocable access key, saved in Studio's plugin settings as
   `subanimations_token`. Every plugin request uses that key, not your
   password. **Unlink Studio** on the site revokes it at any time.

### Studio 3D animation studio

The plugin's **Studio · 3D animation studio** section works from the server's
shot plan for your story:

- **Build set** constructs the 3D sets (one zone per location), rigged R6-style
  cast with faces and hair, props and per-shot camera angles inside
  `workspace.SubAnimationsStudio`, then leaves the camera live in the viewport.
- **Record 3D** films that scene with Roblox's `StudioCaptureService`
  (`CaptureScreenshot`), uploads the frames to `/api/plugin/studio/frame`, and
  the server cuts them into a 1080 × 1920 MP4 with narration, music and
  captions. Studio asks for screenshot permission the first time; choose
  **Allow**. The plugin needs a Studio build that includes
  `StudioCaptureService` (update Studio if the button reports it is missing).
- **Stop** cancels a running recording and cleans up the temporary session.

Each speaker is voiced separately and only one line plays at a time; in
dialogue shots the camera frames the character who is speaking.

You can also override the URL at runtime for advanced setups by storing
`subanimations_base` in the plugin's settings, but rebuilding with your domain
is the normal path.

---

## 7. Domain names, emails and branding

The site uses `subanimations.com` as a placeholder in:

- `legal/terms.html`, `legal/privacy.html`, `legal/refunds.html`,
  `legal/press.html`
- `server/scenes.py` (the end card URL)
- `README.md`

If your domain is different, replace `subanimations.com` with your domain
before deploying. Keep `SUBANIMATIONS_PUBLIC_URL` in sync.

The press page also references `press@`, `hello@`, `privacy@` and `billing@`
addresses. Create those mailboxes or change the addresses.

---

## 8. Data, backups and storage

All state lives in `/app/data`:

- `subanimations.db` — accounts, plugin link codes, stories, jobs, videos
- `secret.key` — generated session secret (if no env secret)
- `videos/<CODE>/` — `final.mp4` (captioned), `clean.mp4` (caption-free master
  for the editor), `stems/voice.wav` + `stems/music.wav`, `captions.json`,
  `timeline.json`, `poster.jpg`, `meta.json`, `story.json` and the editor's
  `edit.json` / `audio/` once the video has been edited
- `studio/` — temporary Studio capture sessions (frames upload while
  recording; a session is deleted once its cut finishes, and stale failed
  sessions are pruned automatically at startup)
- `tts/`, `frames/`, `thumbs/` — caches

The bundled `DEMO01` video is restored automatically the first time the
container starts against an empty disk.

Back up a Docker volume:

```bash
docker run --rm \
  -v subanimations-data:/data \
  -v "$PWD":/backup \
  alpine tar czf /backup/subanimations-backup.tgz -C /data .
```

Renders are roughly 5–20 MB each. A 10 GB disk holds hundreds of videos; clear
old ones from `data/videos/` when needed.

---

## 9. Limits and expectations

- First render after a restart can take longer while voices warm up.
- Edge TTS is a free Microsoft endpoint. If Microsoft rate-limits it, retry
  later; there is no paid key required in this build.
- Every line gets its own voice slot (the whole line plus a 0.9 s gap), so two
  narrators/speakers never talk over each other. Videos rendered before this
  fix keep their old audio until you render them again.
- Studio captures upload one frame roughly every 0.17 s (6 fps) and the server
  upscales to 1080 × 1920 at 30 fps. A 60 s story is ~360 frames of temporary
  disk in `data/studio/`, removed after the cut finishes.
- Email validation is syntactic plus a built-in throwaway/typo-domain list; the
  app does not send verification emails, so no SMTP service is required.
- Keep one app process. Horizontal scaling would split the in-memory queue from
  the SQLite database.
- The app has no admin dashboard. Accounts are created as guests automatically.
- If you make the site public, add rate limiting at the proxy/host level; video
  rendering is CPU-heavy.

---

## 10. Local checklist after changing anything

```bash
python run.py
```

Open <http://127.0.0.1:4173/>, then check:

- `/api/health`
- the demo download
- Account → Create account (bad email shows an inline error + suggestion,
  weak password shows the strength meter, then signup / sign in works)
- Account → Create link code, then paste the code into the plugin's
  **Link account** box
- the editor: open the demo → Edit, trim/split, captions, audio, Export
- `/plugin/SubAnimations.rbxmx`
- one short render end-to-end (one speaker at a time, no overlapping lines)
- Studio: Write story → Build set → Record 3D → the finished cut on the site
