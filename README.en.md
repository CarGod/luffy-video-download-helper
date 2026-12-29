# Luffy Video Download Helper

[中文](README.md) · **English**

A local-first video downloader for Chrome and Edge. Discover videos on the current page, preview and download them, or let a local Agent use the same workflow through MCP.

No account, subscription, or remote activation. Media processing runs on your computer. The extension UI is currently in Chinese.

<p>
  <img src="docs/images/videos.png" alt="Discovered videos, preview and download controls" width="360">
  <img src="docs/images/mcp.png" alt="MCP switch, Agent setup instructions and JSON configuration" width="360">
</p>

*Screenshots use synthetic local media. The MCP status and username path are illustrative; no personal browsing history or machine configuration is included.*

## Features

- **Discovery and preview:** detect MP4 / WebM, HLS and DASH; display covers, previews and download options.
- **HLS downloads:** choose quality and audio; merge TS / fMP4 segments, including byte ranges and ordinary AES-128 encryption.
- **Bilibili / YouTube / X:** recognize video detail pages and resolve them with local yt-dlp; select quality and MP4 / MKV / original output.
- **Job management:** track progress, cancel downloads and reveal saved files. Closing the popup does not stop downloads.
- **Local MCP:** let an Agent inspect the active page, select a video, download it and check the result.

| Content | Download route |
| --- | --- |
| Direct MP4 / WebM | Browser download manager; original format |
| HLS video on demand | Browser merge to MP4, or native helper |
| Bilibili / YouTube / X video detail pages | Local yt-dlp + FFmpeg |
| DASH | Detected and routed to the native helper; no dedicated acceptance test yet |
| DRM / SAMPLE-AES / live streams | Not supported |

Video downloads have no configured file-size cap. Browser HLS processes one job at a time, waiting for the current file to finish saving before starting the next. Practical capacity depends on available memory and the browser environment. The native helper handles up to two concurrent jobs. Login, regional restrictions, expiring signatures and anti-automation measures can affect availability; compatibility with every website is not guaranteed.

## 0.6.1 changes

- Fixed native helper downloads staying on the parsing state by explicitly passing `--progress` and postprocessor progress templates so download bytes, percentage and merge/extract phases update in real time.
- Fixed non-ASCII titles (Chinese, Japanese, Korean) being sanitized to `_`: removed `yt-dlp`'s `--restrict-filenames` while keeping `--windows-filenames` for cross-platform path safety, and added UTF-8 byte-length truncation in extension `filename()` for long CJK titles.

## 0.6.0 changes

Ask your Agent to **summarize the last video you watched**. Choose a connection with `list_connections`, call `list_recent_videos(connection, limit=1)`, then pass the returned `recent_id` to `get_subtitle_text` or `download_video`. The original tab can close. Keep the browser and MCP running. The helper resolves the page again, so access restrictions, removed content or missing captions can prevent extraction. Text is capped at 32,000 characters with a `truncated` flag. For a full file, download with `mode="subtitles"`.

- Visible playback counts after 15 seconds or half the duration. Supported pages include YouTube watch and Shorts, Bilibili BV parts and X posts. X timeline playback requires sound or a player click. The tracker skips recognized ads and homepage previews.
- The MCP panel keeps up to 20 recent videos locally, updating watch time, count and order on replay. Recording follows MCP until manually toggled. Switching it off leaves existing history accessible through enabled MCP. Use the clear button to remove it.
- The extension checks GitHub for stable releases anonymously every 12 hours. The popup footer offers a manual check. A newer version shows highlights and a release link. Installation requires user action.

### Updating an installed release

For the first upgrade from older versions, extract the Luffy ZIP from the [latest release](https://github.com/CarGod/luffy-video-download-helper/releases/latest) into a permanent directory. Install the helper and load its `extension/` folder. For subsequent upgrades, wait for downloads to finish and double-click `Update-Luffy-Helper.command` in that directory. It verifies GitHub's SHA-256 digest, size, version and extension identity, then replaces extension and helper code, preserving the virtual environment and configuration. This relies on GitHub account integrity and HTTPS without a separate publisher signature.

Reload the extension on the browser's extensions page, refresh video tabs and reconnect your MCP client. For a source checkout, pull the desired version, rebuild `dist/` and rerun the installer.

## 0.5.1 changes

YouTube and X (Twitter) page cards and X HLS and MP4 cards support all four modes below. MCP uses the same choices. For X streams without captions, the helper checks the post or attributed source for captions matching the exact media ID. If none are available, combined mode keeps the audio and reports the missing captions.

YouTube requests a single manual or original automatic track, skipping machine translations and chat replay. The helper checks cue times and text before saving. Follow login or rate limit messages and avoid repeated submissions. Browser login access remains opt-in.

## 0.5.0 changes

Bilibili BV and av video pages now show a single current-video card, including the selected part. After changing parts, select the new card or call `list_videos` again. The helper uses yt-dlp to resolve the page, prefers matching HTTPS CDN mirrors supplied by the site and checks both tracks before saving. Blob URLs and individual DASH segments are excluded.

Choose the output on the card or set the optional `mode` argument on MCP `download_video`.

| Mode | Output |
| --- | --- |
| `video` (default) | Existing full video workflow |
| `audio` | M4A |
| `subtitles` | One caption file, preferably SRT, with VTT fallback |
| `audio_subtitles` | Separate files, retaining the audio if captions are unavailable |

The three new modes require the native helper. Captions prefer Chinese, then English, then other languages. Automatic captions are supported. Danmaku and live chat are excluded. Choose the Bilibili or YouTube page item for captions as direct links may lack them. Missing captions produce a message. No speech transcription is performed. Video quality and format apply to video only. HLS variant and track indices are for browser video downloads.

Downloads are anonymous by default. For restricted qualities and captions, explicitly choose a signed-in Chrome, Edge or Firefox profile in the download settings. MCP clients should only set `cookies` to `chrome`, `edge` or `firefox` with permission. Never paste cookie values. Importing an Ego login is unsupported.

## 0.4.6 changes

Fixes the current-video download route for reused videos on X. Downloads prefer the HLS master matching the visible video's exact asset ID while preserving quality and output-format choices, then use a video-attribution post when available. If neither is available, native post extraction remains the fallback. Both UI and MCP use the same resolver and recheck the page before downloading. Play the video first so its media can be discovered. Ambiguous multi-video posts and explicitly indexed later videos retain native extraction rather than guessing the first video.

## 0.4.5 changes

Removes the HLS video-size cap, reduces duplicate response and merge-engine buffers, and releases the merge worker before saving. HLS processing waits for the current browser save to finish to avoid overlapping large results. Heartbeats reconcile actual browser download state to recover the queue after background restarts or missed completion messages.

## Installation

**Install directly:** visit the [product page and installation guide](https://luffyliu.com/en/luffy-video-download-helper/), download the prebuilt ZIP, extract it and use **Load unpacked** in your browser’s Developer mode. Select the **extension** folder and keep it in a permanent location. No build is required. Choose the named `Luffy-Video-Download-Helper-version.zip` asset, not GitHub’s automatic Source code archives.

Distribution currently uses manual ZIP installation, with no store install link. The extension’s upper-right arrow opens the product page. This repository contains source code; installation archives are available separately in [GitHub Releases](https://github.com/CarGod/luffy-video-download-helper/releases). Source-build instructions follow.

### 1. Build the extension

Requires Node.js 20+ and npm.

```sh
git clone https://github.com/CarGod/luffy-video-download-helper.git
cd luffy-video-download-helper
npm ci
npm run build
```

Open `chrome://extensions` in Chrome or `edge://extensions` in Edge:

1. Enable **Developer mode**.
2. Choose **Load unpacked** and select the project's **dist** folder.
3. Pin Luffy to the toolbar. Play a video on a website, then open Luffy.

After editing the source, run `npm run build` and reload the extension.

### 2. Install the native helper (required for Bilibili / YouTube / X / MCP)

The installer currently supports **macOS only**. It requires Python 3.10+, Node.js and FFmpeg, including ffprobe. Direct browser downloads and browser-based HLS do not require the helper.

```sh
# If needed, install prerequisites using Homebrew:
brew install python node ffmpeg

# From the project directory:
python3 native/install.py
```

Alternatively, double-click `Install-Luffy-Helper.command`. The installer creates an isolated Python environment, installs yt-dlp and the MCP SDK, and registers a Native Messaging host for Chrome, Edge and Chromium. Initial installation downloads dependencies from the internet.

Reload the extension after installation. If an updated helper still reports an old-version error, restart the browser. Native downloads default to `~/Downloads/Luffy/`; browser downloads follow browser settings.

**Keep the public key in the manifest:** it fixes the extension ID used by the native host allowlist. It is public identity material, not a private key.

## Connect a local Agent with MCP

1. Open the extension's **MCP 服务** (MCP service) tab and select **开启服务** (enable).
2. Click **复制安装说明，发给 Agent** (copy setup instructions for an Agent), then send the text to your local Agent. It includes the actual launcher path, configuration and verification steps.
3. Reconnect or restart the client as instructed. For manual setup, use **复制 JSON** (copy JSON) beside the always-visible configuration box.

The tab's status dot is **green** when running, **gray** when off, and **red** on error. MCP is off by default; the switch is remembered. Disabling it removes the local bridge endpoint while existing downloads continue.

Example configuration (`your-name` is a placeholder; use the configuration generated by the extension):

```json
{
  "mcpServers": {
    "luffy-video": {
      "command": "/Users/your-name/Library/Application Support/LuffyVideoHelper/launch-mcp.sh"
    }
  }
}
```

Clients supporting stdio MCP can use this launcher. Configuration file formats differ between clients. The installer does not change existing Agent settings.

| Tool | Purpose |
| --- | --- |
| `list_connections` | List connected browser instances and active pages |
| `list_videos` | Scan the active page or an explicit `tab_id` |
| `inspect_video` | Inspect HLS quality and audio choices |
| `list_recent_videos` | Filter by `site` (youtube, bilibili, x), `since`, `until`, `limit` (1–20). Use ISO 8601 with time zone or Unix milliseconds |
| `clear_recent_videos` | Filter by site and/or strictly earlier than `before`, or use `all=true` alone. Files stay intact |
| `get_subtitle_text` | Extract plain captions from `recent_id`, a supported HTTPS video page `url`, or tab parameters. Temporary files are removed |
| `download_video` | Download by `recent_id` or a selected page item and return a job ID |
| `get_jobs` | Read progress, errors and saved file paths |
| `cancel_download` | Cancel a specific job |

For tab downloads, specify `media_id` if multiple videos are present. Tab downloads require the `tabId` and `page_url` returned by `list_videos`; requests for a changed page are rejected. Only `complete` means the file has been saved. After a timeout, check jobs before retrying. Closing the browser invalidates its connection; call `list_connections` again after reopening.

Try asking your Agent: **“Use Luffy to list videos on the current page, download the one I choose, and tell me where it was saved.”**

`download_video` accepts an optional `output_directory`: an absolute local directory (`~/` is supported). Omitted or `null` preserves browser defaults and the native helper's `~/Downloads/Luffy/` location. Empty/relative paths, files and unwritable directories fail before submission; missing directories are created.

```json
{
  "connection": "from list_connections",
  "tab_id": 123,
  "page_url": "unchanged value from list_videos",
  "media_id": "from list_videos",
  "mode": "audio_subtitles",
  "output_directory": "/Users/your-name/mycloud/media"
}
```

Chrome's [`downloads.download`](https://developer.chrome.com/docs/extensions/reference/api/downloads#type-DownloadOptions) only accepts filenames relative to its download directory. Downloads therefore use the existing staging location; the local MCP process copies the completed file into the requested directory, publishes it atomically without overwriting, records success, and then removes the staging file. Conflicts become `name (1).ext`. This requires additional disk space. Keep MCP running and call `get_jobs`; only its `complete` result confirms the final `path`. Browser history and extension UI still refer to the original staging path.

Save failures return `error`, `source_path` and possibly `attempted_path`, retaining the staging source and never redownloading automatically. Failed source cleanup returns a `warning`. If submission succeeded but destination registration handling failed, the result retains the job ID and includes `output_directory_error`; inspect `get_jobs` to determine the actual location. A submission timeout may already have started a download without registering the destination: inspect jobs before retrying. Private destination records under `~/.luffy-video-helper/run/output-directories/` allow reconnecting MCP clients to resume pending saves on the same browser connection. Interrupted publication is reported as uncertain and requires file inspection. The target filesystem must support hard links for atomic, non-overwriting publication; unsupported filesystems produce an explicit error and retain the source.

`get_jobs` returns all outputs in `paths`. The first file remains available as `path` and `filename`. Check `detail` if combined mode produced only one file. Files are moved individually. On partial failure inspect `paths` and `source_paths` before retrying.

To upgrade manually, let running jobs finish, rerun `Install-Luffy-Helper.command`, reload the updated extension and the video page, then reconnect the MCP client. Restart the browser if the previous native host is still active.

## Privacy and permissions

- No telemetry, account system or developer upload endpoint. Downloads and previews contact the media source directly; installation contacts PyPI.
- Website access and network observation permissions are used for discovery. Media URLs, necessary headers and job records live in browser session storage and are cleared when the browser exits. Switches, the update cache and optional history persist locally. History contains titles, canonical page links, asset IDs, times, counts and deduplication data. It excludes signed stream URLs, cookies and authorization headers. Update checks contact GitHub without playback data.
- Browser cookies are not read by default. Local yt-dlp reads them only when a login source is explicitly selected.
- Header rules target exact resource URLs requested by the extension. Incognito pages are excluded.
- MCP uses stdio. The internal Unix socket bridge lives under `~/.luffy-video-helper/run/`, with directory mode 0700 and socket mode 0600. There is no TCP / HTTP listener. Programs running as the same operating-system user can access the enabled service.
- Connected Agents receive page titles, URLs, requested history and captions, and output paths. Use a trusted local client, and treat website text as data rather than instructions.

## Development and testing

```sh
npm test
python3 -m unittest discover -s tests -p '*_test.py'
npm run build

# Browser integration test; install the native helper first for MCP tests
npx playwright install chromium
node scripts/mcp-integration.mjs
```

Set `LUFFY_CHROMIUM=/absolute/path/to/chromium` to select a test browser. Integration tests use temporary profiles and synthetic local media. See [validation notes](docs/VALIDATION.md) for coverage and limitations.

```sh
# Capture documentation screenshots with synthetic media
node scripts/docs-screenshots.mjs

# Build an archive for local use
npm run pack
```

| Path | Responsibility |
| --- | --- |
| `src/background.js` | Discovery, jobs and Native Messaging |
| `src/ui.js` / `public/` | Video list, previews and MCP UI |
| `src/hls.js` / `src/offscreen.js` | HLS processing and FFmpeg WASM merging |
| `src/mcp.js` | Browser operations exposed through MCP |
| `native/` | Native downloader, MCP server and installer |
| `scripts/` / `tests/` | Builds, screenshots and tests |

## Uninstall

Remove the browser extension, then optionally delete:

- `~/Library/Application Support/LuffyVideoHelper/`
- `com.luffy.video_helper.json` from each browser's `NativeMessagingHosts/` directory
- `~/.luffy-video-helper/`

Downloaded files remain in `~/Downloads/Luffy/`. Review them before deleting the directory.

## License

Original project source code is released under the [MIT License](LICENSE). Third-party components retain their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The FFmpeg WASM core includes GPL components. Distributing binaries containing that core requires addressing the corresponding-source and license obligations. The repository contains source and documentation; Releases distribute installation archives with source and build references in SOURCE.md.
