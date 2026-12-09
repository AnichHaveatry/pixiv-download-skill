---
name: pixiv-download
description: Download pixiv series or single artworks — URLs like https://www.pixiv.net/user/<uid>/series/<sid> or https://www.pixiv.net/artworks/<id>. Saves original images with their original filenames — series episodes under <author>/<series title>/, single artworks under <author>/ — and writes a pixiv.txt caption per work. Use whenever the user gives a pixiv URL or asks to download pixiv images.
---

# pixiv-download

One bundled script does the whole job. Do not re-explore pixiv's HTML, AJAX
endpoints, or image CDN; just run it.

## Run

Script: `${CLAUDE_SKILL_DIR}/scripts/pixiv_download.py`
(Python 3 with `requests`).

```powershell
python -I -X utf8 "${CLAUDE_SKILL_DIR}\scripts\pixiv_download.py" --url "<pixiv URL>" --out "<destination>"
```

- `-X utf8` is required on Windows consoles with a GBK code page: without it, a
  title containing an emoji crashes the print with
  `UnicodeEncodeError: 'gbk' codec` before downloading. `-I` implies `-E`, so
  `PYTHONUTF8`/`PYTHONIOENCODING` env vars do not work; the `-X` flag does.

- Accepted URLs: `https://www.pixiv.net/artworks/<id>`,
  `https://www.pixiv.net/user/<uid>/series/<sid>` (also `/users/`, `/en/`,
  or no scheme).
- `--out` defaults to the current directory. If the user names a destination
  (e.g. `pixiv`), pass it; otherwise the working directory is fine.
- Options: `--workers N` (default 4), `--limit N` (series debug: first N
  episodes), `--phpsessid XXX` (only if probing fails; normally unnecessary),
  `--proxy URL` (auto-detected otherwise).

## Output

```
<out>/<author>/<series title>/<NN title>/<illust_id>_p<N>.<ext>  series episode
<out>/<author>/<title>/<illust_id>_p<N>.<ext>                    single artwork
<out>/<author>/<...>/pixiv.txt                                  one per work
```

- Series downloads are grouped under a folder named after the series
  (`<author>/<series title>/`), with one `<NN title>` folder per episode;
  single artworks go directly under `<author>/<title>`. Same-title works by
  one author get `(2)`, `(3)` suffixes. Never put series
  episode folders directly under `<author>/`.

- Filenames are the originals from `i.pximg.net` (e.g. `123456789_p0.png`).
- `pixiv.txt` layout: artwork URL, blank line, `series title #N` (series works
  only), title, description (`<br>` → newline), blank line, tag row.
- Tag row: space-separated labels `R-18`/`R-18G`, `AI生成` (aiType==2),
  `原创` (isOriginal) when applicable, then each tag as
  `#tag+EnglishTranslation` separated by spaces (translations from the
  `?lang=en` detail API; the R-18 label is not repeated as a hashtag).

## How it works (troubleshooting reference)

- pixiv's web API refuses R-18 image lists to logged-out guests, but the image
  CDN `i.pximg.net` serves the originals anonymously.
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
- If pixiv is unreachable from your network, set `HTTPS_PROXY` or configure
  the Windows system proxy; the script picks either up automatically.
- Re-running resumes: files already present are skipped.

## After running

1. Check the exit code (0 = every page downloaded).
2. Report in the user's language: output path, episode/work count, total
   pages, and any failures.
3. For long series, use Bash `run_in_background`, then summarize when done.
4. Do not edit the script unless the user asks. If it fails, read its output
   first; a stuck probe usually means the network/proxy is down.
