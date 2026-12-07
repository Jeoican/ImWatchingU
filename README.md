<div align="center">

# ImWatchingU

**Who unfollowed whom, which song quietly disappeared from the playlist — and a permanent copy of what was posted before it was deleted.**

A self-hosted social-media watcher. It polls public profile pages on a schedule, diffs every result against the last snapshot, and reports only real changes: a track added or removed, a follower count that moved, a person who followed or unfollowed. It also keeps a copy of the posts themselves — original images, author-interacted comments, post audio — so that a deleted post stays readable after the platform forgets it.

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-1.65-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![iOS](https://img.shields.io/badge/iOS-16%2B-black?logo=apple&logoColor=white)](#ios-client)
[![Dependencies](https://img.shields.io/badge/web%20framework-none-lightgrey)](#why-no-framework)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

English | [简体中文](README.zh-CN.md)

</div>

---

## What it does

| | NetEase Cloud Music | Weibo | Douyin | Xiaohongshu |
|---|---|---|---|---|
| Follower / following counts | ✅ | ✅ | ✅ | ⚠️ login required |
| Playlist track add / remove | ✅ | — | — | — |
| Per-user diffs (who followed / unfollowed) | ⚠️ following readable, followers need login | ⚠️ login required | ❌ not implemented | ❌ not implemented |
| Post archive (text, original images) | — | ✅ | ✅ | ✅ |
| Author-interacted comments | — | ✅ | — | — |
| Post audio (BGM) | — | — | ✅ | — |
| Works without any login | ✅ | ✅ | ✅ | ❌ |

Three principles shape the design:

**No fabricated history.** The first run only establishes a baseline. Nothing is ever reported as "changed" until there are two snapshots to compare.

**Fail loudly, never silently.** A `check` that cannot read a private profile or hits an expired session raises a visible error in the run log instead of quietly writing a zero.

**Archive is append-only.** Once a post is stored it is never physically deleted; when it disappears upstream, only its `state` changes.

## The dashboard

One card per target — current values, 7-day delta, 30-day trend line — plus a reverse-chronological change feed. Tabs for the archive (grid of original images, per-post detail, comment thread), a music player for watched NetEase playlists, and settings for targets, login sessions and tokens. Run a scan, add or remove targets, and complete QR-code logins from the browser; no terminal needed.

> _Screenshots are not shipped: `data/` is gitignored, so the repo carries no captured state._

## Quick start

### Docker (recommended)

One container runs both the scheduled scans and the web dashboard.

```bash
git clone https://github.com/Jeoican/ImWatchingU.git
cd ImWatchingU

cp config.example.yaml config.yaml
# edit config.yaml — set the accounts you want to watch, flip enabled: true

docker compose up -d --build
open http://localhost:8080
```

### Local (no Docker)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium

cp config.example.yaml config.yaml

# resolve a profile link into the id the config expects
.venv/bin/python -m imwatching.cli resolve netease "https://music.163.com/#/user/home?id=xxxxx"
.venv/bin/python -m imwatching.cli resolve weibo   "https://weibo.com/u/xxxxx"
.venv/bin/python -m imwatching.cli resolve douyin  "https://v.douyin.com/xxxxx"

.venv/bin/python -m imwatching.cli check     # one scan now
.venv/bin/python -m imwatching.cli report    # writes report.html
.venv/bin/python -m imwatching.webapp        # dashboard on :8080
```

> On macOS, `SW_BROWSER_CHANNEL` defaults to `chrome` and uses your installed Google Chrome. Elsewhere, set it to an empty string to use Playwright's bundled Chromium.

## Configuration

```yaml
poll_interval_minutes: 60      # scheduler interval; keep >= 30, these platforms rate-limit
browser_headless: true

targets:
- name: netease-someone
  platform: netease
  id: "1234567890"             # numeric user uid
  enabled: false
  options:
    watch_playlists: all       # all, or a list of specific playlist ids
    metrics: [followers, following]
    people: [following, followers]   # per-user diffs; followers need login
    max_users: 500             # cap on list reads — big accounts have millions

- name: weibo-someone
  platform: weibo
  id: "1234567890"
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # keep posts, original images, author comments

- name: douyin-someone
  platform: douyin
  id: "MS4wLjABAAAA..."        # sec_uid — not the @handle, use `resolve`
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # notes, video covers, BGM

- name: xhs-someone
  platform: xiaohongshu
  id: "000000000000000000000000"   # 24-char user id
  enabled: false
  options:
    metrics: [followers, following]
    archive: true              # notes, original images
```

`config.yaml` itself is gitignored — it holds real account ids. Only `config.example.yaml` is tracked.

### Option reference

| Key | Values | Meaning |
|---|---|---|
| `watch_playlists` | `all` or `["<id>", ...]` | Which playlists to diff, track by track |
| `metrics` | `followers`, `following`, `posts`, `works`, `likes`, `notes` | Numeric counters to diff. Availability varies by platform — Weibo has `posts`, Douyin `works`/`likes`, Xiaohongshu `notes` |
| `people` | `following`, `followers` | Per-user diffs — produces "A followed B", "C unfollowed D". **Only NetEase and Weibo implement this**; configuring it for Douyin or Xiaohongshu only produces a "not supported" line in every run |
| `max_users` | integer, default 500 | Read at most N entries from a list. The log states the cap explicitly |
| `archive` | bool, default true | Keep posts, images, comments and BGM for Weibo / Douyin / Xiaohongshu |
| `ignore_empty` | bool, default true | Skip newly created empty playlists so they don't flood the feed |

## Login

Three of the four platforms need a session for anything beyond public counters. Two ways to get one.

**From the dashboard** — click a platform badge, then `Start login`. A real browser launches behind Xvfb inside the container, the QR code renders straight in the web page, and you scan it with the app. Cookies land in `data/state.json` and take effect immediately; no restart.

**From the CLI** — opens Chrome on your machine:

```bash
.venv/bin/python -m imwatching.cli login xiaohongshu
.venv/bin/python -m imwatching.cli export-state     # for containers: writes data/state.json
docker compose restart                   # picks up the new state
```

### Session detection

Presence of a cookie is not proof of login. All three platforms hand out tracking cookies (`SUB` on Weibo, `web_session` on Xiaohongshu, `ttwid` on Douyin) to visitors who never signed in. The watcher therefore probes for signals that only exist after authentication — Weibo's `isLogin` field, whether Xiaohongshu redirects to `/login`, Douyin's `sessionid` — and reports guest sessions correctly as signed out.

Sessions expire (typically weeks; Douyin sooner). `imwatching status` reports per-platform validity and flags targets that have failed three runs in a row.

## Content archive

For Weibo, Douyin and Xiaohongshu the watcher stores what was published, not just how many.

- **Posts** — text, original HTML (keeps emoji), timestamp, engagement counts, repost context.
- **Images on disk, not in SQLite** — a single Weibo original can be 4126×5556 at 4.6 MB. Only the relative path, size and checksum go in the database.
- **Original quality** — Xiaohongshu detail pages hand out a 1080-wide CDN variant by default; the collector resolves the real `ci.xiaohongshu.com` original (HEIC is converted to JPEG at native pixels). `imwatching upgrade-media` re-fetches history that was saved in the compressed tier.
- **Author-interacted comments only** — a popular post can carry 725 comments and reading all of them trips risk control. Only comments the author replied to, liked, or that sit under an author reply are kept.
- **Douyin audio** — the BGM of a note or video is downloaded and attached to the post, so the feed can play it later.

### Three states, not two

| State | Meaning |
|---|---|
| `alive` | Still visible on the platform |
| `deleted` | Confirmed gone (Weibo `/ajax/statuses/show` returns `error_code=20101`) |
| `hidden` | Outside the readable window, survival unknown — Weibo's `mymblog` caps at roughly the newest 45 posts even when `statuses_count` is 90 |

Collapsing `hidden` into `deleted` would report "got deleted" for everything the crawler simply could not reach. The distinction is deliberate.

Deleting a post never deletes the archive row. The images, text and comments stay.

## Music

Watched NetEase playlists double as a music library.

- Playlist and track metadata come from local snapshots — no upstream request, no latency, and the 1000-track song tables stay out of `/api/state`.
- A play URL is resolved on demand through the NetEase `weapi`: the link carries a time-stamped signature, so it cannot be cached.
- Returned `http://` CDN URLs are upgraded to `https://`, so iOS App Transport Security needs no plaintext exception and `AVPlayer` just works.
- Lyrics come from the same API with timestamped lines for the in-app scroller.

## iOS client

`ios/` is a SwiftUI app (iOS 16+, `SocialWatch.xcodeproj`) that talks to the same HTTP API.

- Dashboard cards and the change feed
- Archive browsing: grid → detail, pinch-to-zoom, progressive decoding, save to Photos
- A full-screen player: cover, scrolling lyrics, background audio, remote controls
- A Douyin-style immersive feed for archived notes, with per-post BGM
- Local cache and startup probe so a cold launch does not flash empty
- Token stored on device only; the app never holds your password

The server address is entered once (`jeoi.tech:5671` style). Bare IP or `localhost` is assumed to be plain HTTP on a LAN; a domain is forced to HTTPS.

## Access control

Authentication is **off by default** — with no tokens configured the API stays open, which keeps first-run and upgrades from locking you out. Issuing the first token flips it to mandatory for every `/api/*` route.

| Client | Credential | Why |
|---|---|---|
| App / scripts | `Authorization: Bearer sw_...` | Clean, immune to browser policy |
| Web | `sw_session` HttpOnly cookie | `<img src="/api/archive/media">` is a native browser load and cannot send custom headers |

Three routes are exempt: `/api/health` (the container healthcheck cannot carry a token), `/api/auth/status` (the page asks "do I need to log in?" before anything else) and `/api/auth/login`.

Tokens are stored as sha256 hashes in `data/auth.json`; the plaintext appears once, at issue time. The file is watched by fingerprint, so issuing or revoking on the host takes effect inside the container without a restart.

```bash
imwatching token issue  -n iphone-14pro --note "main phone"   # plaintext shown once
imwatching token list                                          # names and times only
imwatching token revoke -n iphone-14pro                        # immediate, cookies die too
imwatching token disable                                       # temporary off switch
```

## Change notifications

At the end of each scan, all changes are merged into a single message; no changes, no message. Both the scheduled run and the manual "scan now" button trigger it. A failed notification is logged and never breaks the scan.

```yaml
notify:
  enabled: false
  channels:
    serverchan: false    # WeChat via ServerChan Turbo
    bark: false          # iPhone via Bark
  max_names_per_group: 10
```

Keys come from the environment (`SW_NOTIFY_SERVERCHAN_KEY`, `SW_NOTIFY_BARK_KEY`, `SW_NOTIFY_BARK_SERVER`, `SW_NOTIFY_PROXY`, `SW_DASHBOARD_URL`) or from the dashboard panel, which writes `data/notify.json`. Environment wins. `imwatching notify-test` verifies the chain without running a scan.

## Deployment

The bundled compose file is a single service; put a reverse proxy in front of it.

```
phone / browser ──HTTPS──> Caddy :443 ──HTTP(loopback)──> socialwatch :8080
```

- Bind the container to loopback (`127.0.0.1:8080:8080`) and let the proxy own the public port. Publishing plain HTTP to the internet hands credentials to anyone on the path.
- `deploy/Caddyfile.example` and `deploy/README.md` cover TLS termination, the HTTP→HTTPS redirect and a go-live checklist.

A real deployment here is an iStoreOS NAS: container on `127.0.0.1:8891`, Caddy serving `jeoi.tech:5671` from a manually managed acme.sh certificate. Note that with `tls <cert> <key>` in the Caddyfile, **Caddy does not renew anything** — the acme.sh cron does, and only if port 80/443 (or a DNS-01 hook) is reachable. If those ports are closed, the certificate simply expires.

## HTTP API

The dashboard is driven entirely by these; all JSON.

| Method | Path | Description |
|---|---|---|
| GET | `/` | Dashboard |
| GET | `/api/state` | Everything: cards, events, runs, sessions, archive stats (8 s cache) |
| GET | `/api/events` | Change feed; `?limit= ?target= ?platform=` |
| GET | `/api/health` | Targets failing three or more consecutive runs |
| GET | `/api/archive/list` | Archived posts, cursor-paginated; `?target= ?platform= ?state=` |
| GET | `/api/archive/item` | One post with media and comments |
| GET | `/api/archive/media` | Image bytes (supports `ETag` / `304`, generates thumbnails) |
| GET | `/api/archive/audio` | Post BGM stream with range support |
| GET | `/api/music/playlists` | Watched playlists with track counts |
| GET | `/api/music/songs` | Tracks of one playlist, from snapshots |
| GET | `/api/music/url` | Fresh signed play URLs for song ids |
| GET | `/api/music/lyric` | Timestamped lyrics |
| GET | `/api/img` | Image proxy for avatars and covers — host allowlist, per-hop redirect checks |
| POST | `/api/check` | Trigger a scan; body `{"target": "platform:id"}` to narrow |
| POST | `/api/login/start` | Begin a QR login session |
| GET | `/api/login/status` | Poll session state |
| GET | `/api/login/shot` | Base64 JPEG of the login screen |
| POST | `/api/login/cancel` | Abort a session |
| POST | `/api/targets` | Add a target |
| PUT | `/api/targets/{idx}` | Enable/disable or change options |
| DELETE | `/api/targets/{idx}` | Remove a target (history is kept) |
| GET / POST | `/api/auth/*` | Status, login, logout, token issue/revoke |
| GET / POST | `/api/notify*` | Notification status, save, test, connectivity probe |

Config edits are written atomically — temp file, validate, in-place replace — so a crash mid-write can't corrupt `config.yaml`.

## Storage

`data/watch.db`, SQLite in WAL mode with a 30-second busy timeout:

- `snapshot` — raw observed values and track id lists, for diffing and trend lines. A detail blob identical to the previous one is stored as NULL and read back by back-reference; playlist song tables are ~90 KB each and rarely change, so this removes most of the file's redundancy
- `event` — one row per real change, e.g. `2026-11-17 09:12 · playlist "Late night" · removed "Song" — Artist (Album)` or `followers 1000 → 1012 (+12)`
- `run_log` — pass/fail and duration per scan, for debugging
- `content`, `content_media`, `content_comment`, `content_music` — the archive

Images live under `data/archive/<target_key>/<post_id>/<seq>.jpg` (`SW_ARCHIVE_ROOT` moves them to another disk). Drop `config.yaml` and `data/` onto another machine and it picks up exactly where it left off.

## Architecture

```
ImWatchingU/
├── imwatching/                # the package
│   ├── config.py              # single source of truth for all paths
│   ├── cli.py                 # Command-line entry point
│   ├── webapp.py              # HTTP server (stdlib only) + JSON API
│   ├── loginsession.py        # QR login: Xvfb + headful browser + frame capture
│   ├── scheduler.py           # In-container polling loop
│   ├── runner.py              # Scan executor shared by CLI, web, and scheduler
│   ├── notify.py              # Change digest (ServerChan / Bark)
│   ├── core/                  # Platform-agnostic domain logic
│   │   ├── engine.py          #   Diffing and event generation
│   │   ├── store.py           #   SQLite layer (WAL)
│   │   ├── report.py          #   Report aggregation, shared by page and API
│   │   ├── archive.py         #   Archive schema and on-disk media
│   │   ├── archive_collect.py #   Per-platform post collection
│   │   ├── archive_query.py   #   Archive reads for the API
│   │   ├── media_upgrade.py   #   Re-fetch compressed images at original size
│   │   ├── music.py           #   NetEase playlist reads, play URLs, lyrics
│   │   ├── thumbs.py          #   Thumbnail generation
│   │   └── auth.py            #   Token store, cookies, verification
│   └── platforms/             # Platform collection adapters
│       ├── browser.py         #   Browser session layer (Douyin/Weibo/XHS)
│       ├── netease.py         #   Playlist and track collection
│       ├── netease_social.py  #   NetEase following / follower lists (AES-CBC + RSA)
│       └── weibo_social.py    #   Weibo following / follower lists
├── ios/SocialWatch/           # SwiftUI client (iOS 16+)
├── web/index.html             # Dashboard; no build step, edits apply on refresh
├── scripts/verify_docker.py   # Static validation of the Docker setup
├── config.example.yaml        # Configuration sample
├── Dockerfile / docker-compose.yml
├── entrypoint.sh / run.sh
└── pyproject.toml
```

The layering is deliberate: `core/` knows nothing about any specific platform, `platforms/` only handles fetching data, and diffing, storage, archiving and reporting stay platform-independent. Adding a platform means adding one module under `platforms/`.

Every path — config file, database, login state, archive root, dashboard page — resolves through `imwatching/config.py`.

### Why no framework

The whole dashboard is `http.server` and `sqlite3`. No Flask, no FastAPI, no npm. The image stays small, startup is instant, and there is no dependency-resolution surface to break during a long deployment. `web/index.html` is a single file — open it, edit it, refresh.

### Environment variables

| Variable | Default | Notes |
|---|---|---|
| `SW_PROFILE_ROOT` | `data/browser` | Browser profile root. **Must differ between host and container** |
| `SW_BROWSER_CHANNEL` | `chrome` | Empty string → Playwright's bundled Chromium (use in containers) |
| `SW_BROWSER_NO_SANDBOX` | unset | `1` adds `--no-sandbox`; required when running as root |
| `SW_STATE_FILE` | `data/state.json` | Injected storage state |
| `SW_ARCHIVE_ROOT` | `data/archive` | Where original images and audio are stored |
| `SW_AUTH_FILE` | `data/auth.json` | Token list (sha256 only) |
| `SW_PUBLIC_BASE_URL` | unset | Public base URL used when building share links |
| `SW_NOTIFY_*` | unset | ServerChan / Bark keys, proxy, dashboard URL |
| `PORT` / `HOST` | `8080` / `0.0.0.0` | Dashboard binding |

## Containerization notes

These are all things that broke first and were fixed afterwards, kept here so you don't rediscover them.

| Symptom | Cause and fix |
|---|---|
| Chromium won't start as root | Add `--no-sandbox --disable-dev-shm-usage` (`SW_BROWSER_NO_SANDBOX=1`) |
| Headless launch fails, no browser found | Playwright looks for a separate headless shell; pin the full Chromium binary |
| **Host login lost after running the container** | Linux Chromium rewrites the macOS profile — cookie encryption differs. Container uses `data/browser_container`, host uses `data/browser` |
| Config write fails on a bind mount | Files on bind mounts can't be renamed over. Write temp → validate → in-place overwrite |
| SQLite "database is locked" | WAL mode plus `busy_timeout=30000` |
| Archive writer blocks every web query | Archive uses autocommit instead of one long transaction; a full scan otherwise holds the write lock for minutes |
| Browser profile already in use | Scanning, login polling, account resolution, and retries each get a separate profile directory |
| Image and Playwright version drift | `playwright==1.65.0` pinned to match `mcr.microsoft.com/playwright/python:v1.65.0-noble` |

The profile-isolation one is worth repeating: sharing `data/browser` between host and container destroys the login state on **both** sides, because the two Chromium builds encrypt cookies differently.

Measured on a Mac mini: image 2.6 GB on disk, first build ~10 min then seconds cached; container idle around 1 GB RSS with Chromium resident; one scan across four targets (three with archive) takes 60–70 s.

## Scheduling

In Docker the built-in scheduler handles it. On a bare machine, either use cron or the bundled launchd template (macOS, hourly — edit `StartInterval` to taste):

```bash
cp com.socialwatch.plist.example ~/Library/LaunchAgents/com.socialwatch.plist
launchctl load ~/Library/LaunchAgents/com.socialwatch.plist
launchctl list | grep socialwatch
```

`run.sh` wraps a scan plus a report rebuild, appends failures to `data/alert.log`, and rotates logs past 5 MB.

## Caveats

- **Poll no faster than every 30 minutes.** All four platforms rate-limit aggressively; frequent requests trigger risk controls that fail the entire run.
- **Xiaohongshu always requires login**, and its session expires every few weeks. When it does, every run fails with "session expired" until you re-scan the QR code.
- **Douyin's `sec_uid` is not the @handle.** Use `imwatching resolve` on a profile URL.
- **Per-user diffs are NetEase and Weibo only.** Douyin and Xiaohongshu have no working list collector, so `people` on those platforms is noise — leave it out.
- **A vanished playlist is kept, not dropped.** Deleting a playlist and making it private look identical from the outside, so the playlist stays in the list with a `gone` badge, its last known track list and the time it was last seen — and stops counting toward the playlist total.
- **A cleared playlist looks like a mass deletion.** That is the correct reading of a real clear, but a transient empty response from upstream looks identical; if you see hundreds of removals and then the same tracks added back an hour later, check the playlist by hand before believing it.
- **NetEase occasionally withholds a track name** for signed-out visitors; the entry then shows `歌曲(id 12345)` with the id still correct.
- **Big follower lists are capped, not fully read.** A ten-million-follower account cannot be enumerated; the log always states how many entries were actually read.
- **Private profiles are marked, not guessed.** If someone hides their following list, the watcher records the count and says the list itself is inaccessible.
- **The archive holds other people's public posts**, often at full resolution. It runs on your own disk under your own token; don't republish it or hand out links.
- **Built for personal observation of public data.** Don't point it at bulk harvesting or commercial redistribution.

## License

MIT — see [LICENSE](LICENSE).

<div align="center">
<sub>Not affiliated with NetEase, Weibo, ByteDance, or Xiaohongshu. Use responsibly.</sub>
</div>
