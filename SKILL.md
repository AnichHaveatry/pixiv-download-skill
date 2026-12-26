---
name: pixiv-download
description: Download pixiv series or single artworks in original quality — URLs like https://www.pixiv.net/user/UID/series/SID or https://www.pixiv.net/artworks/ID, including ugoira animations when requested. Saves originals with their original filenames under ./pixiv and writes a pixiv.txt caption per work; flags works that belong to a series and non-image works so the user can be asked whether to download them, and asks whether saved ugoira frame zips should be converted to video/GIF. Use whenever the user gives a pixiv URL or asks to download pixiv images.
---

# pixiv-download

One bundled script does the whole job. Do not re-explore pixiv's HTML, AJAX
endpoints, or image CDN; just run it.

## Before running: ask the user how to save (required)

Every time the skill is invoked for a download, ask the user which layout they
want **before** running the script — use `AskUserQuestion` with these three
options (unless the user has already stated their choice for this request;
never guess silently). Single artworks that are not part of a series simply
omit the series level in every layout.

1. **不压缩（原样文件夹）** → `--mode plain`
   `./pixiv/<作者>/<合集>/<作品>/图片.png` (single work:
   `./pixiv/<作者>/<作品>/图片.png`)
2. **原地压缩** → `--mode zip`
   `./pixiv/<作者>/<合集>/<作品>.zip` (single work:
   `./pixiv/<作者>/<作品>.zip`); the zip sits next to / replaces the work
   folder, and its root directly lists the images + `pixiv.txt` (no outer
   folder inside the zip).
3. **加作者前缀并移到根目录** → `--mode flat`
   `./pixiv/[<作者名>] <合集>/<作品>.zip` for series works, or
   `./pixiv/[<作者名>] <作品>.zip` for single works; the zip root again
   directly lists the images + `pixiv.txt`.

In modes 2 and 3 each work is downloaded to a temporary folder first, then
compressed by the script with 7-Zip's fixed zip settings (Deflate, maximum
compression, all threads, no password; Python's `zipfile` at maximum
compression if 7z is missing), verified (entry names + CRC), and the
temporary folder is deleted. The exact flags live only in the script.

## Run

Script: `scripts\pixiv_download.py`
(Python 3 with `requests`; already installed).

```powershell
python -I -X utf8 "scripts\pixiv_download.py" --url "<pixiv URL>" --mode plain|zip|flat
```

- `-X utf8` is required on Windows consoles with a GBK/Chinese code page:
  without it, a title containing an emoji crashes the print with `UnicodeEncodeError: 'gbk' codec`
  before downloading. `-I` implies `-E`, so `PYTHONUTF8`/`PYTHONIOENCODING`
  env vars do not work; the `-X` flag does.

- Accepted URLs: `https://www.pixiv.net/artworks/<id>`,
  `https://www.pixiv.net/user/<uid>/series/<sid>` (also `/users/`, `/en/`,
  or no scheme).
- Pass several URLs in one run by repeating `--url`, or with
  `--url-file <file>` (one URL per line; blank lines and `#` comments are
  ignored). The chosen `--mode` and `--out` apply to every URL; each URL
  prints its own `[i]`/`[+]`/`[?]`/`[convert?]`/`[series]` lines and one
  `[done]` total closes the run.
- `--out` defaults to `./pixiv` (relative to the working directory). Pass
  `--out` only when the user names another destination.
- `--mode` is the user's choice from the question above: `plain`, `zip`, or
  `flat` (defaults to `plain` only if omitted).
- `--ugoira` downloads ugoira animations as their original frame zip, saved
  as-is; the script then prints a `[convert?]` line. Without `--ugoira` the
  script skips each ugoira work and prints a
  `[?] <id> <title>: non-image work (ugoira)` line for it (see After running).
- Options: `--workers N` (default 4), `--limit N` (series debug: first N
  episodes), `--phpsessid XXX` (only if probing fails; normally unnecessary),
  `--proxy URL` (auto-detected otherwise).

## Output

```
plain:  ./pixiv/<author>/<series title>/<NN title>/<illust_id>_p<N>.<ext>
        ./pixiv/<author>/<title>/<illust_id>_p<N>.<ext>
zip:    ./pixiv/<author>/<series title>/<NN title>.zip
        ./pixiv/<author>/<title>.zip
flat:   ./pixiv/[<author>] <series title>/<NN title>.zip
        ./pixiv/[<author>] <title>.zip
pixiv.txt                                inside each work folder / zip root
```

- Series downloads are grouped under `<author>/<series title>/` (or the
  `[<author>] <series title>/` collection folder in flat mode), with one
  entry per episode (`<NN title>`); single artworks go directly under
  `<author>/` (or `[<author>] <title>.zip` at the root in flat mode).
  Same-title works by one author are numbered `(1)`, `(2)`, ... in
  publish-time order (`createDate`) once a title collides; a lone work keeps
  the unnumbered name, and an existing unnumbered file is renamed when a
  sibling arrives. Never put series
  episode folders directly under `<author>/` in plain mode.
- In zip / flat modes the zip root contains the files directly (no top-level
  folder): the images plus `pixiv.txt`. The original downloaded folder is
  removed once the zip passes verification.
- Filenames are the originals from `i.pximg.net` (e.g. `123456789_p0.png`).
- Ugoira (`--ugoira`): the work's entry holds pixiv's original frame archive
  `<illust_id>_ugoira1920x1080.zip` exactly as served (a zip of JPEG frames)
  beside `pixiv.txt`; in zip / flat modes the outer `<title>.zip` therefore
  contains that original zip plus `pixiv.txt`.
- `pixiv.txt` layout: artwork URL, blank line, `series title #N` (series works
  only), title, description (`<br>` → newline), blank line, tag row, blank
  line, `发布时间: YYYY-MM-DD HH:MM:SS (JST)` (the work's `createDate`).
- Timestamps: each page image `pN` gets filesystem mtime = publish time
  (`createDate`) + N × 2 seconds, ascending in web page order (numeric `N`,
  so `p10` comes after `p9`); a ugoira zip gets mtime = publish time. In
  zip / flat modes the timestamps are set on the temp files before packing,
  so 7-Zip stores them in the zip entries and extraction restores the order;
  packing verifies each entry's time.
- Tag row: space-separated labels `R-18`/`R-18G`, `AI生成` (aiType==2),
  `原创` (isOriginal) when applicable, then each tag as
  `#tag+EnglishTranslation` separated by spaces (translations from the
  `?lang=en` detail API; the R-18 label is not repeated as a hashtag).

## After running

1. Check the exit code (0 = every requested page/file downloaded). Read the
   `[done]` line: `downloaded` pages/files, `skipped`, `failed`, and
   `nonimage` (ugoira works skipped pending the user's answer).
2. Report in the user's language: chosen layout, output path, work and page
   count, and any failures. For long series, run the script with Bash
   `run_in_background`, then summarize when done.
3. Act on the question lines the script printed — after the requested works
   are downloaded, ask the user with `AskUserQuestion` (put all questions
   from one run in one call when several appear):
   - `[?] <id> <title>: non-image work (ugoira)` — ask whether to download
     the animation. On yes, re-run the same command with `--ugoira` added;
     already-downloaded works are skipped. That run then prints a
     `[convert?]` line for the saved animation.
   - `[convert?] <id> <title>: original ugoira zip saved as-is` — ask whether
     to convert the saved frame zip into an animation/video (MP4 or GIF).
     On yes, extract the frames from `<id>_ugoira1920x1080.zip` (inside the
     work folder or the outer zip) and encode them with ffmpeg: MP4 as
     `-c:v libx264 -pix_fmt yuv420p -movflags +faststart`, or GIF with
     palettegen/paletteuse; use 30 fps unless frame delays are available
     (`ugoira_meta`). Write `<id>_ugoira.mp4` or `<id>_ugoira.gif` into the
     same work entry beside the original zip, keeping `pixiv.txt` and the
     original frames zip unless the user asks to replace it.
   - `[series] <id> is #N/M of series "<title>": <series URL>` — printed for
     single-artwork runs whose work belongs to a series. Tell the user the
     downloaded work is episode N of an M-episode series and ask whether to
     download the whole series. On yes, run the script on the series URL with
     the same `--mode` and `--out`; works already downloaded are skipped.
4. Do not edit the script unless the user asks. If it fails, read its output
   first; a stuck probe usually means the proxy is down.

## How it works (troubleshooting reference)

- pixiv's web API refuses R-18 image lists to logged-out guests, but the image
  CDN `i.pximg.net` serves the originals anonymously.
- Right-click / manually saved pixiv images (`<id>_p<N>_master1200.jpg`) are
  1200-px re-encodes, not originals; only the `img-original` URL below yields
  the original `<id>_p<N>.<ext>`.
- Original URL pattern:
  `https://i.pximg.net/img-original/img/YYYY/MM/DD/HH/MM/SS/<id>_p<N>.<ext>`
  in JST, derived from the work's `createDate`; the seconds are not exposed by
  the API, so the script probes 00–59 trying png/jpg/gif in waves of up to 12
  concurrent HEAD requests (`PROBE_WORKERS`), sending
  `Referer: https://www.pixiv.net/`.
- Pages appended in a later edit are stored under the work's
  `uploadDate`/`reuploadDate` path instead of `createDate`'s, so URLs built
  from page 0's stem 404 for exactly those pages. If `createDate` probing finds
  nothing the script probes page 0 at the other dates, and any page that still
  fails is re-probed individually at those dates before being counted as
  failed.
- Ugoira animations (`illustType` 2) have no image pages; the original frame
  archive is probed at
  `https://i.pximg.net/img-zip-ugoira/img/YYYY/MM/DD/HH/MM/SS/<id>_ugoira1920x1080.zip`
  the same way (JST from `createDate`, seconds 00–59). The `ugoira_meta` API
  returns 404 to logged-out guests.
- Series membership is walked via `seriesNavData.next` from `firstIllustId`
  (`/ajax/illust/<id>`), no login needed. `[series]` hints take `total` and
  `userId` from `/ajax/series/<sid>`.
- Network access: the script reads `HTTPS_PROXY` or the Windows system
  proxy when present; direct connection otherwise.
- Re-running resumes: files already present are skipped; in `zip`/`flat`
  modes a work whose verified archive already exists is skipped.
- In `flat` mode the empty leftover author/series staging folders are removed
  after archiving.
