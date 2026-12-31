# SUBANIMATIONS

SUBANIMATIONS turns a story prompt (or your own script) into a finished
1080 × 1920 Roblox-style short with neural narration, word-by-word captions,
music and a built-in video editor. It includes a real Roblox Studio plugin with
a 3D animation studio and viewport recording.

The project lives in [`SUBANIMATIONS/`](SUBANIMATIONS/) and has two deployable
pieces when online:

| Piece | Where | What it does |
| --- | --- | --- |
| Website | Cloudflare Worker (`wrangler.jsonc` + `worker.js`) | Serves the static site and proxies `/api/*`, `/media/*`, `/v/*` to the backend |
| Backend | Railway / Render / Docker VPS (`SUBANIMATIONS/Dockerfile`) | Flask + ffmpeg + SQLite: accounts, stories, renders, editor, plugin linking |

Cloudflare's static Worker cannot run the Python/ffmpeg backend by itself, so
the Worker needs an `API_ORIGIN` variable pointing at the deployed backend.

- **Full deployment guide:** [`SUBANIMATIONS/DEPLOY.md`](SUBANIMATIONS/DEPLOY.md)
- **Run locally:** double-click `SUBANIMATIONS/Start SUBANIMATIONS.bat` or run
  `python run.py` inside `SUBANIMATIONS/`, then open <http://127.0.0.1:4173/>.
- **Free to use:** unlimited renders, all 19 voices, no watermark, no paywall.

Never commit `data/secret.key`, `data/subanimations.db`, `.env`, caches or
personal renders. The included `.gitignore`, `.assetsignore` and
`.dockerignore` keep them out of Git, Cloudflare assets and Docker images.
