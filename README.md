# Any Downloader

Paste a YouTube or Instagram link, pick a format, save the file. No accounts, no database.

- `backend/`: FastAPI + [yt-dlp](https://github.com/yt-dlp/yt-dlp) + ffmpeg
- `frontend/`: Next.js (App Router), TypeScript, Tailwind CSS

You are responsible for respecting copyright and each platform's terms. Only download content you
own or that is licensed for download.

## Run with Docker

```sh
docker compose up --build
```

Open <http://localhost:3000>. The API is on <http://localhost:8000>, with interactive docs at
`/docs`. To change settings, `cp .env.example .env` and edit it.

## Run locally

Needs Python 3.11+, Node 20.9+, and `ffmpeg` on your PATH (`brew install ffmpeg` or
`apt install ffmpeg`). Deno, the JavaScript runtime yt-dlp needs for YouTube, is installed by pip.

```sh
# Terminal 1
cd backend
python3.12 -m venv .venv            # any 3.11+
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --no-proxy-headers

# Terminal 2
cd frontend
npm ci
npm run dev
```

The backend reads environment variables, not `.env` itself. To use one locally, start uvicorn with
`--env-file ../.env` (needs `pip install python-dotenv`) or export the variables. For the frontend,
put `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local`.

### Tests

```sh
cd backend && .venv/bin/python -m pytest
cd frontend && npm run lint && npx tsc --noEmit
```

The download tests run real ffmpeg against a fake CDN. They need no network and are skipped if
ffmpeg is missing.

## Chrome extension

`extension/` is a Manifest V3 extension with no build step. It needs a running backend for YouTube
and Instagram.

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Click **Load unpacked** and choose the `extension` folder.
3. If the backend isn't on `http://localhost:8000`, set its address in the extension's settings.

It adds a Download button to videos, lists direct media files found on any page, adds right-click
entries, and has a download list with a queue. `extension/sites.js` mirrors `backend/app/urls.py`;
change them together.

It doesn't download adaptive streams (HLS/DASH) from other sites, and doesn't split files into
parallel connections.

## Instagram cookies

Some public posts work without a login, but Instagram refuses many anonymous requests. To supply a
session:

1. Log in with a **spare account**. Visitors to your server can download anything that account can
   see, and Instagram may restrict it.
2. Export that session as a Netscape-format `cookies.txt`.
3. Docker: save it as `cookies/instagram.txt` (`chmod 644`) and set
   `IG_COOKIES_FILE=/cookies/instagram.txt` in `.env`. Locally: set `IG_COOKIES_FILE` to its path.

The file is never modified. Git ignores `cookies/`.

## Updating yt-dlp

YouTube and Instagram change constantly, and an old yt-dlp simply stops working. **Update every
couple of weeks, and first whenever extraction starts failing.**

1. See what's running: `curl localhost:8000/api/health`
2. Set the latest [release](https://pypi.org/project/yt-dlp/) in `backend/requirements.txt`
3. Run the tests, then `docker compose up -d --build backend`

## API

The contract is [backend/openapi.json](backend/openapi.json). After changing an endpoint, run
`python -m app.export_openapi` in `backend/`; a test fails if the file is stale.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/info` | `{"url"}` → title, thumbnail, duration, uploader, formats |
| `GET /api/download?url=&format_id=` | The file, as an attachment |
| `GET /api/health` | yt-dlp version; whether ffmpeg and Deno are present |

Errors are `{"error": {"code", "message"}}`. `/api/download` returns a small HTML page instead when
the client accepts `text/html`, because browsers navigate to it directly.

## How downloads work

- **Progressive** (video and audio in one file): proxied through, with the exact size. Resumable.
- **Video-only** (most YouTube resolutions): video and audio are fetched in parallel, piped into
  ffmpeg, and the merged MP4 is streamed out as it is produced. No media is written to disk.
- **M4A** is passed through when the source is AAC. **MP3** is converted on the fly (192 kbps).
- If the source breaks mid-download the connection is cut, so the browser reports a failure instead
  of saving a truncated file as complete.
- A client that disconnects or stops reading has its ffmpeg killed and its slot released.
- User input is reduced to a video ID and the URL is rebuilt from it. yt-dlp's generic extractor is
  disabled, and media is only fetched from the platforms' CDN hosts, including after redirects.

## Deploying

- Set `NEXT_PUBLIC_API_BASE_URL` (then rebuild) and `CORS_ORIGINS` to your public addresses.
- Behind a reverse proxy, set `TRUST_PROXY_HEADERS=true`, otherwise all visitors share one rate
  limit. Make sure the proxy appends `X-Forwarded-For` and the backend isn't reachable around it.
- Turn off response buffering for `/api/download` (nginx: `proxy_buffering off`).
- Keep one backend process. Rate limits and download slots are held in memory.

## Known limitations

- **Merged and MP3 downloads can't be resumed** and show no percentage, because their final size
  isn't known in advance. A pause longer than `STALL_TIMEOUT_SECONDS` ends them.
- **Merged files are fragmented MP4**, the only MP4 variant that can be streamed while it is being
  made. Some older players and editors handle it poorly. To convert one without quality loss:
  `ffmpeg -i in.mp4 -c copy -movflags faststart out.mp4`
- **Above 1080p is AV1 (or VP9)**, since YouTube offers no H.264 there. Older devices may not play it.
- **One option per resolution**, preferring higher frame rate, then progressive files, then H.264.
  Progressive 360p therefore has lower-bitrate audio than a merged file would.
- **Sizes marked `~` are estimates.** The size limit is also enforced while streaming, so a file
  with no known size may be cut off when it reaches the limit.
- **Bot checks.** YouTube may block cloud-provider IPs ("sign in to confirm you're not a bot").
  Visitors see a 429. Residential IPs are usually fine.
- **Instagram** often needs cookies; some public posts work without. Posts without a sound track are
  offered without audio. Posts and reels are supported; stories and profiles are not.
  Only the first video of a carousel is offered.
- **Not supported:** playlists, channels, live streams, premieres, YouTube clips, DRM-protected,
  private, and age-restricted videos.
- **Docker Desktop** (macOS/Windows) hides client IPs, so everyone shares one rate limit there.
- Dark mode follows the operating system; there is no manual switch.
