---
name: pixiv-download
description: Download pixiv series or single artworks — URLs like https://www.pixiv.net/user/<uid>/series/<sid> or https://www.pixiv.net/artworks/<id>. Saves original images with their original filenames and writes a pixiv.txt caption per work. Before downloading, ALWAYS ask the user to pick one of three output layouts (uncompressed folders / one zip per work / author-prefixed zips at the root). Use whenever the user gives a pixiv URL or asks to download pixiv images.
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
compressed to a zip with the parameters from the 7-Zip GUI (zip format,
Deflate, 7-最大压缩 `-mx=9`, 字大小 64 `-mfb=64`, all CPU threads, no
password, no dictionary switch — 32 KB is Deflate's fixed window and 7z
rejects `-md` for zip), verified (entry names + CRC), and the temporary
folder is deleted. 7-Zip CLI (on PATH, or in the standard Program Files install directory)
is used; if missing the script falls back to Python's zipfile.

## Run

Script: `scripts\pixiv_download.py`
(Python 3 with `requests`; already installed).

```powershell
python -I -X utf8 "scripts\pixiv_download.py" --url "<pixiv URL>" --out "<destination>" --mode plain|zip|flat
```

- `-X utf8` is required on Windows consoles with a GBK/Chinese code page:
  without it, a title containing an emoji crashes the print with `UnicodeEncodeError: 'gbk' codec`
  before downloading. `-I` implies `-E`, so `PYTHONUTF8`/`PYTHONIOENCODING`
  env vars do not work; the `-X` flag does.

- Accepted URLs: `https://www.pixiv.net/artworks/<id>`,
  `https://www.pixiv.net/user/<uid>/series/<sid>` (also `/users/`, `/en/`,
  or no scheme).
- `--out` defaults to the current directory. If the user names a destination
  (e.g. `pixiv`), pass it; otherwise the working directory is fine.
- `--mode` is the user's choice from the question above: `plain`, `zip`, or
  `flat` (defaults to `plain` only if omitted).
- Options: `--workers N` (default 4), `--limit N` (series debug: first N
  episodes), `--phpsessid XXX` (only if probing fails; normally unnecessary),
  `--proxy URL` (auto-detected otherwise).

## Output

```
plain:  <out>/<author>/<series title>/<NN title>/<illust_id>_p<N>.<ext>
        <out>/<author>/<title>/<illust_id>_p<N>.<ext>
zip:    <out>/<author>/<series title>/<NN title>.zip
        <out>/<author>/<title>.zip
flat:   <out>/[<author>] <series title>/<NN title>.zip
        <out>/[<author>] <title>.zip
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
- `pixiv.txt` layout: artwork URL, blank line, `series title #N` (series works
  only), title, description (`<br>` → newline), blank line, tag row, blank
  line, `发布时间: YYYY-MM-DD HH:MM:SS (JST)` (the work's `createDate`).
- Timestamps: each page image `pN` gets filesystem mtime = publish time
  (`createDate`) + N × 2 seconds, ascending in web page order (numeric `N`,
  so `p10` comes after `p9`). In zip / flat modes the timestamps are set on
  the temp files before packing, so 7-Zip stores them in the zip entries and
  extraction restores the order; packing verifies each entry's time.
- Tag row: space-separated labels `R-18`/`R-18G`, `AI生成` (aiType==2),
  `原创` (isOriginal) when applicable, then each tag as
  `#tag+EnglishTranslation` separated by spaces (translations from the
  `?lang=en` detail API; the R-18 label is not repeated as a hashtag).

## How it works (troubleshooting reference)

- pixiv's web API refuses R-18 image lists to logged-out guests, but the image
  CDN `i.pximg.net` serves the originals anonymously.
- Right-click / manually saved pixiv images (`<id>_p<N>_master1200.jpg`) are
  1200-px re-encodes, not originals; only the `img-original` URL below yields
  the original `<id>_p<N>.<ext>`.
- Original URL pattern:
  `https://i.pximg.net/img-original/img/YYYY/MM/DD/HH/MM/SS/<id>_p<N>.<ext>`
  in JST, derived from the work's `createDate`; the seconds are not exposed by
  the API, so the script probes 00–59 trying png/jpg/gif, sending
  `Referer: https://www.pixiv.net/`.
- Pages appended in a later edit are stored under the work's
  `uploadDate`/`reuploadDate` path instead of `createDate`'s, so URLs built
  from page 0's stem 404 for exactly those pages. If `createDate` probing finds
  nothing the script probes page 0 at the other dates, and any page that still
  fails is re-probed individually at those dates before being counted as
  failed.
- Series membership is walked via `seriesNavData.next` from `firstIllustId`
  (`/ajax/illust/<id>`), no login needed.
- Network access: the script reads `HTTPS_PROXY` or the Windows system
  proxy when present; direct connection otherwise.
- Re-running resumes: files already present are skipped; in `zip`/`flat`
  modes a work whose verified archive already exists is skipped.
- In `flat` mode the empty leftover author/series staging folders are removed
  after archiving.

## After running

1. Check the exit code (0 = every page downloaded).
2. Report in the user's language: chosen layout, output path, episode/work
   count, total pages, and any failures.
3. For long series, use Bash `run_in_background`, then summarize when done.
4. Do not edit the script unless the user asks. If it fails, read its output
   first; a stuck probe usually means the proxy is down.
