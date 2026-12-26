# pixiv-download — a Claude Code skill

Download pixiv series and single artworks in original quality, no login required.

Give Claude a pixiv URL and it saves every page of every work with its original
filename, grouped by author and series, together with a `pixiv.txt` caption
(title, description, translated tags) for each work.

## Why

pixiv's web API refuses R-18 image lists to logged-out guests, but the image CDN
`i.pximg.net` serves the originals anonymously. This skill reconstructs each
original's URL from the work's creation date and downloads it directly — so it
works without an account and always gets the original file. (A manually saved
image such as `123456789_p0_master1200.jpg` is only a 1200-px re-encode, not the
original.)

## Features

- **Original quality** — files come straight from `i.pximg.net`, with their
  original names (`123456789_p0.png`) and formats (png / jpg / gif).
- **Series aware** — walks the whole series in order and mirrors its structure
  as `<author>/<series title>/<NN title>/`.
- **Three save layouts** — before each download Claude asks which layout you
  want: uncompressed folders (`plain`), one zip per work beside its folder
  (`zip`), or author-prefixed zips moved to the root (`flat`). In the zip
  layouts the archive root directly lists the images + `pixiv.txt` (no outer
  folder) and the temporary folder is removed after verification.
- **No login** — anonymous by default, R-18 originals included; an optional
  `--phpsessid` switches to the official pages API.
- **Metadata** — writes one `pixiv.txt` per work: artwork URL, series title and
  number, title, description, and tags with English translations.
- **Resumable** — files already on disk are skipped, so re-running an
  interrupted download continues where it stopped.
- **Robust** — handles pages appended in later edits (stored under a different
  date path on the CDN) and works whose pages mix png and jpg.

## Install as a Claude Code skill

```powershell
git clone https://github.com/AnichHaveatry/pixiv-download-skill.git "$HOME\.claude\skills\pixiv-download"
```

Requires Python 3.8+ and `requests` (`pip install requests`). Claude Code picks
the skill up in new sessions; then just paste a pixiv URL:

> Download this: https://www.pixiv.net/user/<uid>/series/<sid>

Claude runs the bundled script, reports episode and page counts plus any
failures, and picks up where it left off when re-run.

## Use standalone

```powershell
python -I -X utf8 scripts\pixiv_download.py --url "https://www.pixiv.net/artworks/<id>" --out pixiv
```

Accepted URLs:

- `https://www.pixiv.net/artworks/<id>`
- `https://www.pixiv.net/user/<uid>/series/<sid>` — also `/users/`, `/en/`, or
  without the scheme

Options:

| Option | Meaning |
| --- | --- |
| `--out DIR` | destination (default: current directory) |
| `--mode MODE` | output layout: `plain` (default), `zip`, or `flat` — see Output layout |
| `--workers N` | concurrent downloads (default 4) |
| `--limit N` | series only: first N episodes (debug) |
| `--phpsessid XXX` | use a logged-in session (normally unnecessary) |
| `--proxy URL` | defaults to `HTTPS_PROXY` or the Windows system proxy |

`-X utf8` matters on Windows consoles whose default code page is GBK: without
it, a title containing an emoji crashes the summary print with
`UnicodeEncodeError`. (`-I` implies `-E`, so `PYTHONUTF8` env vars do not help;
the `-X` flag does.)

## Output layout

```
plain:  <out>/<author>/<series title>/<NN title>/<id>_p<N>.<ext>   series episode
        <out>/<author>/<title>/<id>_p<N>.<ext>                     single artwork
zip:    <out>/<author>/<series title>/<NN title>.zip
        <out>/<author>/<title>.zip
flat:   <out>/[<author>] <series title>/<NN title>.zip
        <out>/[<author>] <title>.zip
pixiv.txt                                                         inside each work folder / zip root
```

When the skill is used from Claude Code it asks which of the three layouts to
use before downloading; single artworks not in a series simply omit the series
level. `zip` and `flat` archives are built with the 7-Zip GUI parameters (zip,
Deflate, max compression `-mx=9`, fast bytes 64, all CPU threads, no password;
fallback to Python's `zipfile` if 7z is absent) and contain the images plus
`pixiv.txt` directly at the archive root — no top-level folder.

Filenames are the originals served by the CDN. `pixiv.txt` holds the artwork
URL, `series title #N` for series works, the title, the description, and a tag
row (`R-18`/`R-18G`, `AI生成`, `原创` badges, then every tag with its English
translation).

## How it works

1. Work metadata comes from pixiv's public `/ajax/illust/<id>` endpoint
   (`?lang=en` so each tag carries its translation); series membership is
   walked through `seriesNavData.next`, no login needed.
2. Original images are not listed to guests for R-18 works, so the original URL
   is rebuilt from the work's `createDate` (JST):
   `https://i.pximg.net/img-original/img/YYYY/MM/DD/HH/MM/SS/<id>_p<N>.<ext>`.
   The seconds are not exposed by the API, so `00`–`59` are probed across
   png/jpg/gif with a `Referer: https://www.pixiv.net/` header.
3. Pages appended in a later edit live under the work's `uploadDate` /
   `reuploadDate` path instead of `createDate`'s; pages that 404 at the first
   timestamp are re-probed individually at the later ones before being counted
   as failed.
4. Downloads stream to `<name>.part` and are moved into place when complete,
   so an interruption never leaves a corrupt file behind.

## Disclaimer

For personal use. Respect pixiv's terms of service and the artists' rights —
do not redistribute others' work without permission. R-18 content may be
restricted where you live; you are responsible for what you download.

## 中文速览

把作品或系列的 pixiv 链接交给 Claude 即可：原图、原始文件名，按
`作者/系列/章节` 归档，每部作品附带 `pixiv.txt`（标题、简介、带英文翻译的标签）。
下载前 Claude 会让你从三种保存方式中选择：不压缩原样文件夹 / 每个作品原地打包
zip / 加 `[作者名] ` 前缀并移到根目录的 zip。
无需登录，断点续传，R-18 原图同样可下载。安装：

```powershell
git clone https://github.com/AnichHaveatry/pixiv-download-skill.git "$HOME\.claude\skills\pixiv-download"
```

## License

MIT
