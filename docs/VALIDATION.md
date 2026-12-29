# Validation / 验证说明

Tested on macOS with a temporary Chromium profile. These checks describe specific tested behavior, not universal website compatibility.

## Automated checks

```sh
npm test
python3 -m unittest discover -s tests -p '*_test.py'
npm run build
```

The JavaScript suite covers media classification, filenames, HLS parsing and AES, media grouping, MCP page matching and operation selection. Python checks cover native command construction, format conversion and the Unix socket bridge.

## Bilibili progress and Unicode filenames (0.6.1)

- Offline native tests verify `preparing -> downloading -> merging/converting`
  transitions with non-zero bytes and progress, plus removal of
  `--restrict-filenames` while keeping `--windows-filenames`.
- Regression tests cover Chinese/Japanese/Korean titles with CJK punctuation,
  illegal path and control characters, and UTF-8 byte-safe truncation in both
  `native/host.py` and `src/media.js`.
- Verified live on `https://www.bilibili.com/video/BV1FK411u73S/` (480p cap) in
  a temporary directory: transitioned through `preparing`, `downloading` (8
  updates, `0 -> 98%`), `merging`, `converting`, `complete`, saved as
  `知乎十周年全新品牌片发布：《有问题，就会有答案》 [BV1FK411u73S].mp4`
  (91 UTF-8 bytes, valid video and audio tracks via FFprobe), then cleaned up.

## Recent playback, captions and updates (0.6.0)

- The bundled content script runs against simulated playback and visibility
  events. Tests cover main players, ads, hidden intervals, thresholds, part
  changes, X asset and timeline matching, history toggles and stale reports.
- The background test uses simulated extension and host APIs with no source
  tab. It checks X asset identity, old-host rejection, listing, downloading,
  text extraction, clearing and rejection of expired IDs.
- Native tests use local fixtures and the helper environment. They check
  exact X clip selection, temporary subtitle cleanup, plain text limits,
  MCP schemas and client requests. The output-directory integration harness
  also exercises the real SDK over stdio and an isolated Unix socket.
- Update tests cover numeric version comparison, anonymous requests, caching,
  rejected archives, preservation of configuration and rollback on swap failure.
  Test packages are installed in temporary directories.

Site tests below describe earlier releases. The offline tests do not establish
current availability of live captions or playback on individual websites.

## YouTube and X checks (0.5.1)

Anonymous native jobs used the helper environment with yt-dlp 2026.08.19.
The site checks below used the URLs in `scripts/native-integration.mjs`.
No browser cookies were supplied. Test files were removed after probing
and decoding with FFprobe and FFmpeg.

| Public input | Mode | Observed result |
| --- | --- | --- |
| [X post](https://x.com/oshtru/status/1577855540407197696) | video, 480p cap | MP4, 894,700 bytes. H.264 30.029 s, AAC 30.036833 s |
| Same post | audio | M4A, 487,382 bytes. AAC 30.036875 s |
| Same post | subtitles | No available CC track returned. No output file |
| Same post | audio_subtitles | M4A, 487,382 bytes. Missing captions reported |
| Same asset's HLS master and MP4 rendition | audio_subtitles | M4A, 487,382 and 126,934 bytes respectively. Both 30.036875 s, no CC |
| [YouTube watch page](https://www.youtube.com/watch?v=jNQXAC9IVRw) | all four modes | Sign-in verification required. No files produced |

All five X media outputs decoded fully with `ffmpeg -xerror`. The anonymous
YouTube limitation prevented verification of live YouTube output. Live X
caption export remains unverified. No signed-in browser or installed extension
was changed. JS tests used simulated popup and MCP interfaces for both sites.

The offline Python suite includes split H.264/Opus and muxed H.264/AAC
media, Chinese manual and English automatic tracks, X VTT and segmented
HLS captions, post-to-stream asset matching, SRT conversion, empty cues,
missing tracks, chat exclusion and simulated HTTP 429 responses. It exercises
real yt-dlp and FFmpeg with controlled metadata and local media.

## Bilibili and download modes (0.5.0)

Run Python tests with the helper's Python environment to include the MCP SDK
and yt-dlp cases. The offline media tests use FFmpeg and FFprobe.

```sh
"$HOME/Library/Application Support/LuffyVideoHelper/venv/bin/python" -m unittest discover -s tests -p '*_test.py'
npm run pack
```

- The list and background tests check page identification without media requests,
  stale parts, blocked script injection, single-candidate selection, and older helpers.
- Popup and MCP tests cover mode selection, default routing, invalid modes,
  path lists and partial results. Local audio, video and subtitle fixtures exercise
  the native downloader without a site login.
- In Ego, playback of BV1ZZmdzoEho used a blob URL and separate DASH tracks.
  Running the list model on the observed page and segment paths yielded one page item.
  The built popup was separately exercised with simulated extension APIs in Ego.
- The anonymous native check on that page produced a 480p-capped MP4 with H.264
  and AAC tracks of 1029.76 seconds each, plus a separate M4A in audio mode.
  Both decoded fully. No CC track was accessible anonymously. The combined job
  kept the M4A and explained the missing captions. A successful SRT export was
  verified with a fixture. Signed-in access, live YouTube downloads and a live
  installed-extension-to-host run remain unverified.

## Optional MCP output directory (local change)

The Python suite additionally covers the optional `output_directory` schema,
unchanged default/null calls, absolute paths and `~/`, missing directories,
permission failures, disk/copy failures, nonregular sources, source changes,
atomic collision handling across clients, interrupted publication, durable
pending records, source cleanup warnings, and malformed destination records.
Validation completed with 36 Python tests and the existing 18 JavaScript tests;
the extension build also passed.

Run the offline integration harness with a Python environment containing the
MCP SDK and with FFmpeg available:

```sh
python3 scripts/mcp-output-integration.py
```

It uses the real SDK over stdio, an isolated temporary Unix socket fixture, and
a one-second synthetic MP4. It checks the default saved path, an absolute Unicode
destination, preservation of an existing conflicting file, numbered publication,
SHA-256 byte equality, full video/audio decoding, and autonomous saving before
any `get_jobs` query. Reviewable evidence is saved under ignored
`artifacts/custom-output/`. This harness does not use a real browser connection,
download a public video, install files, or restart the native host. Browser/HLS/
native transport selection is unchanged; the new local save layer operates on
their completed job paths. End-to-end browser integration was not rerun for this
change. Unsupported hard-link filesystems are tested as explicit errors that
preserve the source; no network-share filesystem acceptance test was performed.

## MCP end-to-end test

Install the native helper first, then run:

```sh
npx playwright install chromium
node scripts/mcp-integration.mjs
```

An alternate Chromium executable can be selected with `LUFFY_CHROMIUM`. The test uses a temporary browser profile and FFmpeg-generated media served on `127.0.0.1:18765`.

Verified behavior:

- Official MCP SDK client initialization and tool discovery.
- Active-page video discovery; rejection of stale page URLs.
- Actual MP4 and HLS downloads, checked with ffprobe.
- Cancellation of a slow HLS job.
- Enabling, disabling and restoring MCP settings; socket removal on disable.
- Copying Agent installation instructions and JSON; clipboard contents match the displayed configuration.
- The video tab is shown first; MCP controls live in their own tab.

Additional local browser checks are available in `scripts/integration.mjs` and `scripts/preview-integration.mjs`. They exercise direct files, ordinary / encrypted HLS, fMP4, separate audio, byte ranges and Referer-protected fixtures. Some older UI-specific scripts may need adjustment when the interface changes.

The optional `scripts/native-integration.mjs` and related platform checks access public external video samples and may download files into `~/Downloads/Luffy/`. They are not part of the offline/local fixture suite. Website changes can break these samples independently of local tests.

## Limits

- Windows / Linux native installation and an actual Edge installation have not been validated.
- No dedicated DASH acceptance sample, long-video stress test, or authenticated-cookie download test is included.
- DRM, SAMPLE-AES and live streams are unsupported.
- Video downloads have no configured file-size cap; browser HLS still depends on available memory and processing capacity. Native downloads require separately installed dependencies.

## Local artifacts and documentation screenshots

Generated logs, videos, paths and test screenshots live under ignored `artifacts/`; they are not published. Re-running tests creates fresh local results.

`node scripts/docs-screenshots.mjs` captures the actual UI using synthetic video in a temporary profile. The MCP status and configuration are explicit demonstration values, with a generic `your-name` path. Only those reviewed images under `docs/images/` are intended for publication.

中文：测试产物与真实本机路径不进入版本控制；文档截图使用合成媒体与示例 MCP 配置。上述通过项仅代表对应样例，不代表所有网站、登录状态或操作系统均已验收。

## 0.4.5 resource lifecycle checks (2026-10-26)

The offline HLS resource tests cover unbounded media responses beyond the former
256 MiB threshold using virtual storage, exact response bytes, bounded playlist
and key responses, cancellation, save backpressure, early completion, failure
cleanup, and heartbeat recovery after lost release messages or background
restarts. An active browser save is never released merely because time elapsed.
The build checks and applies the pinned FFmpeg worker buffer-ownership patch.

The matching implementation was also exercised in the installed Ego browser:
two sequential downloads of a six-second synthetic fMP4 HLS video with separate
AAC audio and initialization segments completed. Each output was 517,969 bytes;
ffprobe reported H.264 320×180 plus AAC and a duration of 6.037 seconds. Full
decoding passed, MCP remained available, and no FFmpeg worker remained after
saving. These were local synthetic samples, not external website downloads.

No GB-scale memory-peak benchmark or long-video stress test was performed. HLS
merging still retains its inputs in browser memory rather than streaming them
through disk, so these changes do not establish an unlimited resource capacity.

## 0.4.6 X reused-video checks (2026-11-10)

All 34 JavaScript tests and all 36 Python tests passed; the production extension
build passed. Python checks used the native helper environment containing the
MCP SDK, with no skipped tests. Resolver tests cover exact asset identity,
current-article scoping, audio and initialization-fragment rejection, quality
preservation, attribution fallback, stale/private tabs, navigation during
resolution, and conservative handling of multiple or explicitly indexed videos.
Direct MP4 captures are preview-only: they do not replace a post download, since
generic extraction lacks the height metadata needed for numeric quality caps.

The installed Ego extension was updated and the original failing X post was
tested through its actual **current-video** download button at 720p, without
importing browser cookies. The job completed and saved a 17,961,072-byte MP4.
ffprobe reported H.264 1298×720, AAC audio, and 72.191667 seconds; full FFmpeg
decoding completed without errors. MCP routing/options were covered by unit
tests; an additional live MCP download and all other platform browser suites
were not rerun. Test media, screenshots, raw post data, local paths and account
details are not included in the source commit.
