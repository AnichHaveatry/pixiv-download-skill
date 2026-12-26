# pixiv-download — a Claude Code skill

Download pixiv series, single artworks, and ugoira animations in original quality, no login required.

Give Claude a pixiv URL — a single artwork (`https://www.pixiv.net/artworks/<id>`) or a series
(`https://www.pixiv.net/user/<uid>/series/<sid>`) — and the bundled script saves every page with its
original filename under `./pixiv`, grouped by author and series, plus a `pixiv.txt` caption per work
(title, description, tags with English translations). Before downloading, Claude asks which of three
save layouts you want: uncompressed folders, one zip per work beside its folder, or author-prefixed
zips at the root. After downloading single works it offers to fetch the rest of any series they
belong to, and it asks before downloading ugoira animations (saved as pixiv's original frame zip),
then asks whether you want the frames converted into an MP4 or GIF.

Originals come straight from pixiv's image CDN (a manually saved image is only a 1200-px
re-encode); no account is needed, downloads resume where they stopped, and pages an artist appended
in a later edit are handled.

## Install as a Claude Code skill

```powershell
git clone https://github.com/AnichHaveatry/pixiv-download-skill.git "$HOME\.claude\skills\pixiv-download"
```

Requires Python 3.8+ and `requests` (`pip install requests`). New Claude Code sessions pick the
skill up automatically; then just paste a pixiv URL:

> Download this: https://www.pixiv.net/user/12345/series/67890

## Details

Usage, options, output layout, `pixiv.txt` format and how the download works are documented in
[SKILL.md](SKILL.md) — the single reference for this skill.

## 中文速览

把单幅作品或系列的 pixiv 链接交给 Claude 即可：原图、原始文件名，按作者/系列/章节归档到
`./pixiv`，每个作品附 `pixiv.txt`（标题、简介、带英文翻译的标签）。下载前 Claude 会让你从三种
保存方式中选择：不压缩原样文件夹 / 每个作品原地打包 zip / 加 `[作者名] ` 前缀并移到根目录的 zip。
无需登录，断点续传，R-18 原图同样可下载；作品若属于合集会主动询问是否下载整个合集，遇到动图也会
先询问再下载原始帧 zip（原样保存），之后询问是否转成 MP4/GIF。安装命令见上；详细说明以 SKILL.md 为准。

## Disclaimer

For personal use. Respect pixiv's terms of service and the artists' rights —
do not redistribute others' work without permission. R-18 content may be
restricted where you live; you are responsible for what you download.

## License

MIT
