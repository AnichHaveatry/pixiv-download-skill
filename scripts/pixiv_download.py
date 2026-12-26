#!/usr/bin/env python3
"""Download pixiv series or single artworks without login.

Originals are fetched from i.pximg.net, which serves them anonymously (R-18
included). The web pages API refuses R-18 image lists to guests, so the
original URL is reconstructed from the work's createDate:

    https://i.pximg.net/img-original/img/YYYY/MM/DD/HH/MM/SS/<id>_p<N>.<ext>

(JST). The seconds are not exposed by the API; they are probed 00-59 with
extensions png/jpg/gif. Referer https://www.pixiv.net/ is required. If a
logged-in PHPSESSID is supplied, the official pages API is used instead.

Output layouts (--mode, original filenames preserved, each work gets a
pixiv.txt; same-title works by one author are numbered " (1)", " (2)", ... in
publish-time order once a title collides; each work's page images get mtimes
createDate + 2s * page index, so p0..pN sort earliest->latest in web order):

    plain  <out>/<author>/<series title>/<NN title>/<id>_p<N>.<ext>
           <out>/<author>/<title>/...                          (single artwork)
    zip    <out>/<author>/<series title>/<NN title>.zip
           <out>/<author>/<title>.zip
    flat   <out>/[<author>] <series title>/<NN title>.zip
           <out>/[<author>] <title>.zip

Each .zip holds the images and pixiv.txt directly at its root (no outer
folder) and is compressed with zip/Deflate, -mx=9, fb=64, all CPU threads.
The temporary folder is verified and removed after archiving.

The default --out is ./pixiv. Ugoira animations (illustType 2) are skipped and
reported for confirmation unless --ugoira is given; then the original
i.pximg.net/img-zip-ugoira/.../<id>_ugoira1920x1080.zip is saved as-is in the
work and a [convert?] line asks the user whether to convert it.

Usage:
  python pixiv_download.py --url "https://www.pixiv.net/artworks/<id>"
  python pixiv_download.py --url "https://www.pixiv.net/user/<uid>/series/<sid>"
  python pixiv_download.py --url "<url1>" --url "<url2>" --mode flat
  python pixiv_download.py --url-file urls.txt --mode flat
  python pixiv_download.py --url "..." --out pixiv --mode zip
  python pixiv_download.py --url "..." --ugoira
"""

import argparse
import concurrent.futures
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import zipfile
from datetime import datetime, timedelta, timezone

import requests

ROOT = "https://www.pixiv.net"
IMG_CDN = "https://i.pximg.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JST = timezone(timedelta(hours=9))
EXTS = ("png", "jpg", "gif")
PROBE_WORKERS = 12  # max concurrent HEAD probes while searching timestamps

ARTWORK_RE = re.compile(r"pixiv\.net/(?:[a-z]{2}/)?artworks/(\d+)")
SERIES_RE = re.compile(r"pixiv\.net/(?:[a-z]{2}/)?users?/(\d+)/series/(\d+)")


def system_proxy():
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
        server, _ = winreg.QueryValueEx(key, "ProxyServer")
        if enabled and server:
            return "http://" + server.split(";")[0]
    except Exception:
        pass
    return None


def make_session(phpsessid, proxy):
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Referer": ROOT + "/",
        "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8",
    })
    if phpsessid:
        s.cookies.set("PHPSESSID", phpsessid, domain=".pixiv.net")
    proxy = proxy or system_proxy()
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s, proxy


def ajax_json(session, path, params=None):
    r = session.get(ROOT + "/ajax" + path, params=params, timeout=30,
                    headers={"Accept": "application/json"})
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        raise RuntimeError(
            f"AJAX {path} failed: {data.get('message') or 'unknown error'}")
    return data["body"]


def sanitize(name, maxlen=80):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    return name[:maxlen].rstrip(" .") or "untitled"


def _plain_comment(comment):
    text = re.sub(r"<br\s*/?>", "\n", comment, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip("\n")


def _tag_line(work):
    """R-18 / AI生成 / 原创 labels, then each tag as '#tag+translation'."""
    names = [name for name, _ in (work.get("tags") or [])]
    badges = []
    if "R-18G" in names or work.get("xRestrict") == 2:
        badges.append("R-18G")
    elif "R-18" in names or work.get("xRestrict"):
        badges.append("R-18")
    if work.get("aiType") == 2:
        badges.append("AI生成")
    if work.get("isOriginal"):
        badges.append("原创")
    tokens = []
    for name, translation in work.get("tags") or []:
        if not name or name in ("R-18", "R-18G"):
            continue
        if translation and translation.lower() == name.lower():
            translation = ""
        tokens.append("#" + name + (translation or ""))
    parts = []
    if badges:
        parts.append(" ".join(badges))
    if tokens:
        parts.append(" ".join(tokens))
    return " ".join(parts)


def pixiv_txt_content(work):
    lines = [f"{ROOT}/artworks/{work['id']}", ""]
    if work.get("seriesTitle") and work.get("order"):
        lines.append(f"{work['seriesTitle']} #{work['order']}")
    lines.append(work["title"])
    comment = _plain_comment(work.get("comment") or "")
    if comment:
        lines.append(comment)
    tags = _tag_line(work)
    if tags:
        lines.extend(["", tags])
    published = publish_time_text(work)
    if published:
        lines.extend(["", published])
    return "\n".join(lines) + "\n"


def publish_time_text(work):
    try:
        dt = datetime.fromisoformat(work["createDate"]).astimezone(JST)
    except (KeyError, TypeError, ValueError):
        return ""
    return "发布时间: " + dt.strftime("%Y-%m-%d %H:%M:%S") + " (JST)"


PAGE_STEP = 2  # seconds; zip (DOS) timestamps have 2-second resolution


def work_base_epoch(work):
    dt = datetime.fromisoformat(work["createDate"])
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def page_times(folder, work):
    """(page number, path) of a work's images, ordered by web page index."""
    pat = re.compile(re.escape(f"{work['id']}_p") + r"(\d+)\.[A-Za-z0-9]+$")
    pages = []
    for f in os.listdir(folder):
        m = pat.match(f)
        p = os.path.join(folder, f)
        if m and os.path.isfile(p):
            pages.append((int(m.group(1)), p))
    return sorted(pages)


def apply_page_timestamps(folder, work):
    """Set mtimes so pages run earliest->latest in web page order: pN gets
    createDate + N * PAGE_STEP seconds."""
    base = work_base_epoch(work)
    for n, path in page_times(folder, work):
        t = base + n * PAGE_STEP
        os.utime(path, (t, t))


def get_work(session, illust_id):
    # lang=en lets every tag carry its English translation (Taki Shiina etc.)
    b = ajax_json(session, f"/illust/{illust_id}", {"lang": "en"})
    nav = b.get("seriesNavData") or {}
    tags_raw = b.get("tags")
    if isinstance(tags_raw, dict):
        tags_raw = tags_raw.get("tags") or []
    return {
        "id": str(b["id"]),
        "title": b["illustTitle"],
        "illustType": b.get("illustType"),
        "order": nav.get("order"),
        "seriesTitle": nav.get("title"),
        "seriesId": nav.get("seriesId"),
        "nextId": (nav.get("next") or {}).get("id"),
        "pages": b["pageCount"],
        "xRestrict": b.get("xRestrict"),
        "aiType": b.get("aiType"),
        "isOriginal": b.get("isOriginal"),
        "userName": b.get("userName"),
        "userAccount": b.get("userAccount"),
        "comment": b.get("illustComment") or "",
        "tags": [[t.get("tag") or "",
                  (t.get("translation") or {}).get("en") or ""]
                 for t in tags_raw or []],
        "createDate": b["createDate"],
        "uploadDate": b.get("uploadDate"),
        "reuploadDate": b.get("reuploadDate"),
    }


def get_series_meta(session, series_id):
    meta = ajax_json(session, f"/series/{series_id}", {"lang": "ja", "p": 1})
    for s in meta.get("illustSeries") or []:
        if str(s.get("id")) == str(series_id):
            return s
    raise RuntimeError(f"series {series_id} not found")


def series_hint(session, work):
    """One-line '[series]' hint so the agent can offer the whole series."""
    sid = work["seriesId"]
    title = work.get("seriesTitle") or f"series {sid}"
    total = uid = None
    try:
        info = get_series_meta(session, sid)
        title = info.get("title") or title
        total = info.get("total")
        uid = info.get("userId")
    except Exception:
        pass
    pos = f"#{work.get('order')}" + (f"/{total}" if total else "")
    hint = f'[series] {work["id"]} is {pos} of series "{title}"'
    if uid:
        hint += f": {ROOT}/users/{uid}/series/{sid}"
    return hint


def get_series_works(session, series_id):
    """Works in series order, walked via the seriesNav next-chain."""
    series_info = get_series_meta(session, series_id)
    works, seen = [], set()
    iid = int(series_info["firstIllustId"])
    while iid and iid not in seen:
        seen.add(iid)
        work = get_work(session, iid)
        works.append(work)
        iid = work.get("nextId")
    works.sort(key=lambda w: (w["order"] is None, w["order"] or 0))
    for i, w in enumerate(works, 1):
        if not w["order"]:
            w["order"] = i
    return series_info, works


def get_page_urls(session, illust_id):
    """Exact original URLs from the pages API (needs login for R-18)."""
    body = ajax_json(session, f"/illust/{illust_id}/pages", {"lang": "ja"})
    urls = [p["urls"]["original"] for p in body
            if p.get("urls", {}).get("original")]
    if not urls:
        raise RuntimeError(f"pages API for {illust_id} returned no original URLs")
    return urls


def _head_ok(session, url):
    try:
        return session.head(url, timeout=20, allow_redirects=True).status_code == 200, url
    except Exception:
        return False, url


def _probe_wave(session, pool, urls):
    futs = [pool.submit(_head_ok, session, u) for u in urls]
    for fut in concurrent.futures.as_completed(futs):
        ok, url = fut.result()
        if ok:
            return url
    return None


def probe_page_url(session, work, pool, page=0):
    """Find a real original-image URL by probing i.pximg.net.
    Seconds are probed in waves of up to PROBE_WORKERS concurrent HEADs."""
    dt = datetime.fromisoformat(work["createDate"]).astimezone(JST)
    step = max(1, PROBE_WORKERS // len(EXTS))
    for off in (0, -1, 1, -2, 2):
        m = dt + timedelta(minutes=off)
        base = f"{IMG_CDN}/img-original/img/{m:%Y/%m/%d/%H/%M}"
        for start in range(0, 60, step):
            urls = [f"{base}/{sec:02d}/{work['id']}_p{page}.{e}"
                    for sec in range(start, min(start + step, 60))
                    for e in EXTS]
            hit = _probe_wave(session, pool, urls)
            if hit:
                return hit
    return None


def urls_from_probe(hit_url, pages):
    stem = re.sub(r"_p\d+$", "", hit_url.rpartition(".")[0])
    ext = hit_url.rpartition(".")[2]
    return [f"{stem}_p{i}.{ext}" for i in range(pages)]


def image_dates(work, skip=None):
    """Candidate upload timestamps for image URLs, oldest first. Pages appended
    in a later edit (uploadDate/reuploadDate) get that date's path instead of
    createDate's."""
    out = []
    for key in ("createDate", "uploadDate", "reuploadDate"):
        v = work.get(key)
        if v and v != skip and v not in out:
            out.append(v)
    return out


def _alt_ext_urls(url):
    stem, _, ext = url.rpartition(".")
    return [f"{stem}.{e}" for e in EXTS if e != ext]


def download_page(session, url, folder, retries=3):
    """Download url into folder with the URL basename as filename; on 404 try
    the same page with other extensions (pages of one work can mix png/jpg)."""
    for cand in [url] + _alt_ext_urls(url):
        name = urllib.parse.unquote(
            os.path.basename(urllib.parse.urlparse(cand).path))
        dest = os.path.join(folder, name)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            return dest, "exists"
        tmp = dest + ".part"
        for attempt in range(1, retries + 1):
            try:
                with session.get(cand, stream=True, timeout=90) as r:
                    if r.status_code == 404:
                        raise LookupError("404")
                    r.raise_for_status()
                    n = 0
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(1 << 16):
                            f.write(chunk)
                            n += len(chunk)
                if n == 0:
                    raise IOError("empty body")
                os.replace(tmp, dest)
                return dest, "ok"
            except LookupError:
                if os.path.exists(tmp):
                    os.remove(tmp)
                break  # try next extension
            except Exception as exc:
                if os.path.exists(tmp):
                    os.remove(tmp)
                if attempt == retries:
                    return None, f"{exc} {cand}"
                time.sleep(2 * attempt)
    return None, f"not found (all extensions): {url}"


def ugoira_name(work):
    return f"{work['id']}_ugoira1920x1080.zip"


def probe_ugoira_url(session, work, pool):
    """Probe the original ugoira zip URL (ugoira_meta is 404 to guests)."""
    dt = datetime.fromisoformat(work["createDate"]).astimezone(JST)
    name = ugoira_name(work)
    for off in (0, -1, 1, -2, 2):
        m = dt + timedelta(minutes=off)
        base = f"{IMG_CDN}/img-zip-ugoira/img/{m:%Y/%m/%d/%H/%M}"
        for start in range(0, 60, PROBE_WORKERS):
            urls = [f"{base}/{sec:02d}/{name}"
                    for sec in range(start, min(start + PROBE_WORKERS, 60))]
            hit = _probe_wave(session, pool, urls)
            if hit:
                return hit
    return None


def download_ugoira(session, work, folder, pool):
    """Download the original animated zip into folder; returns 4 counts."""
    os.makedirs(folder, exist_ok=True)
    hit = None
    for cd in image_dates(work):
        hit = probe_ugoira_url(session, dict(work, createDate=cd), pool)
        if hit:
            break
    if not hit:
        print(f"[x] {work['id']} {work['title']}: ugoira original URL not found",
              flush=True)
        return 0, 0, 1, 0
    path, status = download_page(session, hit, folder)
    ok = skipped = failed = 0
    if status == "ok":
        ok += 1
    elif status == "exists":
        skipped += 1
    else:
        failed += 1
        print(f"[x] {work['id']}: {status}", flush=True)
    if not failed and not zipfile.is_zipfile(path):
        failed, ok, skipped = 1, 0, 0
        print(f"[x] {work['id']}: ugoira file is not a valid zip", flush=True)
    if not failed:
        t = work_base_epoch(work)
        os.utime(path, (t, t))
        with open(os.path.join(folder, "pixiv.txt"), "w", encoding="utf-8") as f:
            f.write(pixiv_txt_content(work))
    print(f"[+] {work['id']} {work['title']} (ugoira, original zip) "
          f"ok={ok} skipped={skipped} failed={failed}", flush=True)
    if not failed:
        print(f"[convert?] {work['id']} {work['title']}: original ugoira "
              f"zip saved as-is — ask the user whether to convert it to an "
              f"animation or video (e.g. mp4 or gif)", flush=True)
    return ok, skipped, failed, 0


def download_work(session, work, folder, pool, workers, allow_ugoira=False):
    """Download all pages of one work and write its pixiv.txt.
    Returns (ok, skipped, failed, nonimage_skipped)."""
    if work.get("illustType") == 2:
        if allow_ugoira:
            return download_ugoira(session, work, folder, pool)
        print(f"[?] {work['id']} {work['title']}: non-image work (ugoira); "
              f"skipped — ask the user whether to download, then re-run with "
              f"--ugoira", flush=True)
        return 0, 0, 0, 1
    os.makedirs(folder, exist_ok=True)
    used_date = None
    try:
        urls = get_page_urls(session, work["id"])
        how = "api"
    except Exception:
        hit = None
        for cd in image_dates(work):
            hit = probe_page_url(session, dict(work, createDate=cd), pool)
            if hit:
                used_date = cd
                break
        if not hit:
            print(f"[x] {work['id']} {work['title']}: original URL not found",
                  flush=True)
            return 0, 0, 1, 0
        urls = urls_from_probe(hit, work["pages"])
        how = "probe"
    if len(urls) != work["pages"]:
        print(f"[!] {work['id']}: {len(urls)} URLs for {work['pages']} pages",
              flush=True)

    ok = skipped = failed = 0
    missing = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(download_page, session, u, folder): i
                for i, u in enumerate(urls)}
        for fut in concurrent.futures.as_completed(futs):
            i = futs[fut]
            dest, status = fut.result()
            if status == "ok":
                ok += 1
            elif status == "exists":
                skipped += 1
            else:
                failed += 1
                missing.append(i)
                print(f"[x] {work['id']}: {status}", flush=True)
    if missing and how == "probe":
        # Pages appended in a later edit live under uploadDate/reuploadDate, so
        # the stem derived from page 0 404s for them; probe each page at the
        # other timestamps before giving up.
        for i in sorted(missing):
            hit = None
            for cd in image_dates(work, skip=used_date):
                hit = probe_page_url(session, dict(work, createDate=cd),
                                     pool, page=i)
                if hit:
                    break
            _, status = (download_page(session, hit, folder) if hit
                         else (None, "no original URL"))
            if status in ("ok", "exists"):
                failed -= 1
                if status == "ok":
                    ok += 1
                    print(f"[+] {work['id']} p{i} recovered from later "
                          f"upload date", flush=True)
                else:
                    skipped += 1
    apply_page_timestamps(folder, work)
    with open(os.path.join(folder, "pixiv.txt"), "w", encoding="utf-8") as f:
        f.write(pixiv_txt_content(work))
    print(f"[+] {work['id']} {work['title']} "
          f"({len(urls)} pages via {how}) ok={ok} skipped={skipped} "
          f"failed={failed}", flush=True)
    return ok, skipped, failed, 0


def find_7zip():
    cands = [shutil.which("7z")]
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        pf = os.environ.get(env)
        if pf:
            cands.append(os.path.join(pf, "7-Zip", "7z.exe"))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def work_files(folder):
    return sorted(f for f in os.listdir(folder)
                  if os.path.isfile(os.path.join(folder, f))
                  and not f.endswith(".part"))


def pack_work(folder, archive, work=None):
    """Zip the files inside folder (directly at the archive root) into archive,
    verify the archive, then delete folder. Falls back to zipfile if 7z is
    missing. Returns True on success."""
    files = work_files(folder)
    if not files:
        print(f"[x] nothing to zip in {folder}", flush=True)
        return False
    tmp = archive + ".part"
    if os.path.exists(tmp):
        os.remove(tmp)
    seven = find_7zip()
    try:
        if seven:
            subprocess.run(
                [seven, "a", "-tzip", "-mx=9", "-mm=Deflate", "-mfb=64",
                 f"-mmt={os.cpu_count() or 1}", "-y", "-bso0", "-bsp0",
                 tmp, *files],
                cwd=folder, check=True, capture_output=True)
        else:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED,
                                 compresslevel=9) as zf:
                for f in files:
                    zf.write(os.path.join(folder, f), f)
        with zipfile.ZipFile(tmp) as zf:
            names = zf.namelist()
            if (len(names) != len(files) or set(names) != set(files)
                    or zf.testzip() is not None):
                raise RuntimeError("verification failed")
            if work is not None:
                base = work_base_epoch(work)
                info = {i.filename: i for i in zf.infolist()}
                for n, path in page_times(folder, work):
                    t = time.localtime(base + n * PAGE_STEP)
                    if info[os.path.basename(path)].date_time != t[:6]:
                        raise RuntimeError(
                            f"timestamp mismatch for {os.path.basename(path)}")
                name = ugoira_name(work)
                if name in info:
                    t = time.localtime(work_base_epoch(work))
                    if info[name].date_time != t[:6]:
                        raise RuntimeError(f"timestamp mismatch for {name}")
        os.replace(tmp, archive)
    except Exception as exc:
        if os.path.exists(tmp):
            os.remove(tmp)
        print(f"[x] zip failed for {folder}: {exc}", flush=True)
        return False
    shutil.rmtree(folder)
    return True


def zip_has_file(archive, name):
    if not os.path.isfile(archive):
        return False
    try:
        with zipfile.ZipFile(archive) as zf:
            return name in zf.namelist()
    except Exception:
        return False


def work_in_zip(archive, wid):
    try:
        with zipfile.ZipFile(archive) as zf:
            txt = zf.read("pixiv.txt").decode("utf-8", "replace")
        return f"/artworks/{wid}" in txt
    except Exception:
        return False


def remove_if_empty(path):
    try:
        os.rmdir(path)
    except OSError:
        pass


def artwork_id_from_line(line):
    m = re.search(r"/artworks/(\d+)", line)
    return m.group(1) if m else None


def zip_work_id(archive):
    try:
        with zipfile.ZipFile(archive) as zf:
            txt = zf.read("pixiv.txt").decode("utf-8", "replace")
    except Exception:
        return None
    return artwork_id_from_line(txt.splitlines()[0] if txt else "")


def dir_work_id(folder):
    try:
        with open(os.path.join(folder, "pixiv.txt"), encoding="utf-8") as fh:
            return artwork_id_from_line(fh.readline())
    except OSError:
        return None


def title_variants(directory, stem, ext, is_dir):
    """Existing '<stem><ext>' (n=0) and '<stem> (N)<ext>' entries, sorted by N."""
    check = os.path.isdir if is_dir else os.path.isfile
    try:
        entries = os.listdir(directory)
    except OSError:
        entries = []
    found = []
    base = os.path.join(directory, stem + ext)
    if check(base):
        found.append((0, base))
    pat = re.compile(re.escape(stem) + r" \((\d+)\)" + re.escape(ext) + r"$")
    for e in entries:
        m = pat.match(e)
        if m:
            p = os.path.join(directory, e)
            if check(p):
                found.append((int(m.group(1)), p))
    found.sort()
    return found


def numbered_name(stem, n, ext):
    return stem + ext if n == 0 else f"{stem} ({n}){ext}"


def resolve_title_path(session, directory, stem, ext, is_dir, work, read_wid):
    """Path for a single artwork among same-title siblings of one author.

    A lone work keeps the unnumbered name; once siblings collide they are
    all numbered (1), (2), ... in the author's publish-time order
    (createDate), renaming existing ones when needed. A work already
    present is reused for resume."""
    variants = title_variants(directory, stem, ext, is_dir)
    entries = [[read_wid(p), p] for _, p in variants]
    for ex_wid, p in entries:
        if ex_wid == work["id"]:
            return p
    if not entries:
        return os.path.join(directory, numbered_name(stem, 0, ext))
    dates = {work["id"]: work.get("createDate") or ""}
    for ex_wid, _ in entries:
        if ex_wid and ex_wid not in dates:
            try:
                dates[ex_wid] = get_work(session, ex_wid).get("createDate") or ""
            except Exception:
                dates[ex_wid] = ""
    group = entries + [[work["id"], None]]
    group.sort(key=lambda e: (dates.get(e[0], "") or "9999",
                              int(e[0]) if e[0] else 0))
    renames = []
    new_path = None
    for i, (ex_wid, p) in enumerate(group, 1):
        newp = os.path.join(directory, numbered_name(stem, i, ext))
        if p is None:
            new_path = newp
        elif os.path.normcase(p) != os.path.normcase(newp):
            renames.append((p, newp))
    if renames:
        rename = os.rename if is_dir else os.replace
        tmps = []
        for i, (old, new) in enumerate(renames):
            tmp = new + f".renumber-{os.getpid()}-{i}"
            rename(old, tmp)
            tmps.append((tmp, new))
        for tmp, new in tmps:
            rename(tmp, new)
    return new_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", action="append", default=[],
                    help="pixiv artwork or series URL; repeat for several")
    ap.add_argument("--url-file", default=None,
                    help="text file with one pixiv URL per line ('#' comments "
                         "and blank lines ignored)")
    ap.add_argument("--out", default="pixiv")
    ap.add_argument("--mode", choices=("plain", "zip", "flat"),
                    default="plain",
                    help="plain: folder tree (default); zip: one .zip per work "
                         "beside its folder; flat: '[author] ' prefixed .zip "
                         "files at the output root, series in '[author] series/'")
    ap.add_argument("--phpsessid", default=os.environ.get("PIXIV_PHPSESSID"))
    ap.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0,
                    help="series only: first N episodes (debug)")
    ap.add_argument("--ugoira", action="store_true",
                    help="also download ugoira animations (original zip); "
                         "without it they are skipped and reported for "
                         "confirmation")
    args = ap.parse_args()

    urls = list(args.url)
    if args.url_file:
        try:
            with open(args.url_file, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        urls.append(line)
        except OSError as exc:
            ap.error(f"cannot read --url-file: {exc}")
    if not urls:
        ap.error("at least one --url or --url-file is required")

    session, proxy = make_session(args.phpsessid, args.proxy)
    out_root = os.path.abspath(args.out)
    print(f"[i] proxy: {proxy or '(direct)'} | auth: "
          f"{'PHPSESSID' if args.phpsessid else 'anonymous'} | "
          f"mode: {args.mode}", flush=True)

    total = {"ok": 0, "skipped": 0, "failed": 0, "nonimage": 0}
    with concurrent.futures.ThreadPoolExecutor(max_workers=PROBE_WORKERS) as pool:
        for idx, url in enumerate(urls, 1):
            if len(urls) > 1:
                print(f"[i] === {idx}/{len(urls)}: {url}", flush=True)
            m_series = SERIES_RE.search(url)
            m_art = ARTWORK_RE.search(url)
            if m_series:
                series_id = m_series.group(2)
                series_info, works = get_series_works(session, series_id)
                if args.limit:
                    works = works[:args.limit]
                author = works[0]["userName"] or "unknown"
                author_dir = sanitize(author)
                series_title = sanitize(
                    str(series_info.get("title") or f"series {series_id}"))
                stage_base = os.path.join(out_root, author_dir, series_title)
                flat_base = os.path.join(out_root,
                                         f"[{author_dir}] {series_title}")
                out_base = flat_base if args.mode == "flat" else stage_base
                print(f"[i] series: {series_info['title']} by {author} "
                      f"({len(works)} episodes, "
                      f"{sum(w['pages'] for w in works)} pages)", flush=True)
                for w in works:
                    name = f"{w['order']:02d} {sanitize(str(w['title']))}"
                    folder = os.path.join(stage_base, name)
                    archive = None
                    if args.mode != "plain":
                        archive = os.path.join(out_base, name + ".zip")
                        if (zip_has_file(archive, "pixiv.txt")
                                and work_in_zip(archive, w["id"])):
                            print(f"[=] {w['id']} {w['title']}: "
                                  f"{name}.zip already exists", flush=True)
                            continue
                    o, s, f_, ni = download_work(session, w, folder, pool,
                                                 args.workers, args.ugoira)
                    total["ok"] += o
                    total["skipped"] += s
                    total["failed"] += f_
                    total["nonimage"] += ni
                    if (archive and not ni
                            and not pack_work(folder, archive, w)):
                        total["failed"] += 1
                if args.mode == "flat":
                    remove_if_empty(stage_base)
                    remove_if_empty(os.path.join(out_root, author_dir))
                print(f"[i] output: {out_base}", flush=True)
            elif m_art:
                wid = m_art.group(1)
                work = get_work(session, wid)
                author = work["userName"] or "unknown"
                author_dir = sanitize(author)
                title = sanitize(str(work["title"]))
                stage_base = os.path.join(out_root, author_dir)
                print(f"[i] artwork: {work['title']} by {author}", flush=True)
                if args.mode == "plain":
                    folder = resolve_title_path(session, stage_base, title, "",
                                                True, work, dir_work_id)
                    o, s, f_, ni = download_work(session, work, folder, pool,
                                                 args.workers, args.ugoira)
                    total["nonimage"] += ni
                    out_path = folder
                else:
                    final_base = (out_root if args.mode == "flat"
                                  else stage_base)
                    stem = (f"[{author_dir}] {title}" if args.mode == "flat"
                            else title)
                    archive = resolve_title_path(session, final_base, stem,
                                                 ".zip", False, work,
                                                 zip_work_id)
                    out_path = archive
                    if (zip_has_file(archive, "pixiv.txt")
                            and work_in_zip(archive, wid)):
                        print(f"[=] {work['id']} {work['title']}: "
                              f"{os.path.basename(archive)} already exists",
                              flush=True)
                        o = s = f_ = ni = 0
                    else:
                        m_num = re.search(r" \((\d+)\)\.zip$", archive)
                        n = int(m_num.group(1)) if m_num else 0
                        name = title if n == 0 else f"{title} ({n})"
                        folder = os.path.join(stage_base, name)
                        o, s, f_, ni = download_work(session, work, folder,
                                                     pool, args.workers,
                                                     args.ugoira)
                        if not ni and not pack_work(folder, archive, work):
                            f_ += 1
                        if args.mode in ("flat", "zip"):
                            remove_if_empty(stage_base)
                total["ok"] += o
                total["skipped"] += s
                total["failed"] += f_
                total["nonimage"] += ni
                print(f"[i] output: {out_path}", flush=True)
                if work.get("seriesId"):
                    print(series_hint(session, work), flush=True)
            else:
                print(f"[x] unrecognized pixiv URL: {url} (need /artworks/<id> "
                      f"or /user/<uid>/series/<sid>)", flush=True)
                total["failed"] += 1

    print(f"[done] downloaded={total['ok']} skipped={total['skipped']} "
          f"failed={total['failed']} nonimage={total['nonimage']}",
          flush=True)
    if total["failed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
