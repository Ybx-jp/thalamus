"""Media in a session: what counts as media, where it comes from, and how it is served.

The read view used to show a session's words and nothing it made. A Remotion render, a
deck, a screenshot the session read — all of it sat on disk or in the transcript while
the operator left the console to look at it. This module is the half of the fix that
lives below the feed: it classifies a path or a block, renders the previews a phone can
afford to load, and serves the bytes.

**The transcript is the allowlist.** Nothing here serves a path because a client named
it. `transcript.Feed` records every media item it finds under a numeric id, and the
routes in `server.py` address an item by that id within one session; the path never
crosses the wire inbound. The single widening is a page's own assets (`page_asset`),
for the reason given there.

Previews are made with tools already on the box — ffmpeg for a video's poster frame and
a large picture's thumbnail, poppler's `pdftoppm`/`pdfinfo` for a PDF — and cached on
disk under a key of path, size and mtime, so a file rewritten in place gets a fresh
preview and an unchanged one never costs a second render. A missing tool degrades to
no preview, never to an error the feed has to explain.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import mimetypes
import os
import re
import shutil
import struct
import subprocess
import threading
from pathlib import Path

STATE_DIR = Path.home() / ".thalamus" / "console"
UPLOADS = STATE_DIR / "uploads"
THUMBS = STATE_DIR / "thumbs"

# Extension → (type, word). The type is what the client lays out by — a tile, a
# document row, a chip — and the word is what a chip *says*. Words and not letter
# codes: the house rule is no encoding that needs a legend, and "slides" is read
# where "PPT" has to be decoded.
#
# CSV and Markdown are deliberately absent. Sessions write both constantly as working
# files, and a feed that turned every notes file into a chip would bury the three
# things the operator actually wanted to open.
KINDS: dict[str, tuple[str, str]] = {}
for _ext in ("png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp"):
    KINDS[_ext] = ("picture", "picture")
for _ext in ("mp4", "webm", "mov", "m4v"):
    KINDS[_ext] = ("video", "video")
for _ext in ("mp3", "wav", "m4a", "ogg", "oga", "flac", "aac", "opus"):
    KINDS[_ext] = ("audio", "audio")
KINDS["pdf"] = ("pdf", "PDF")
for _ext in ("html", "htm"):
    KINDS[_ext] = ("page", "page")
# Not `.key`: `e.key` is in every keyboard handler a session writes, and a Keynote file
# on a Linux box is rare enough that missing one costs less than a chip per handler.
for _ext in ("pptx", "ppt", "odp"):
    KINDS[_ext] = ("document", "slides")
for _ext in ("docx", "doc", "odt", "rtf"):
    KINDS[_ext] = ("document", "document")
for _ext in ("xlsx", "xls", "ods"):
    KINDS[_ext] = ("document", "sheet")

_EXT_ALT = "|".join(sorted(KINDS, key=len, reverse=True))
# The types a render produces, and so the only ones a "rendering" card is drawn for.
RENDERED = ("picture", "video", "audio", "pdf")

# A path-shaped token ending in a known extension: absolute, home-relative, or
# relative to the session's directory. No spaces — a path with spaces in prose or a
# command is quoted, and the quotes are what would have to be parsed to get it right;
# missing those is the cheap direction to be wrong in.
PATH_RE = re.compile(
    rf"(?<![\w/.~@%+$}}-])((?:~/|\.{{1,2}}/|/)?(?:[\w.@%+-]+/)*[\w.@%+-]+\.(?:{_EXT_ALT}))(?![\w/])",
    re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s<>\"'()\[\]`]+[^\s<>\"'()\[\]`.,;:!?]")

# A Bash command that plausibly *produces* the media file it names, as opposed to one
# that lists, moves or deletes it. Only a producer's missing output becomes a
# "rendering" card, and then "no file at this path" if the call ends without it:
# `rm old.mp4` names a file that is not there afterwards either, and drawing it at all
# would be noise.
PRODUCER_RE = re.compile(
    r"\b(?:render|ffmpeg|magick|convert|pdftoppm|wkhtmltopdf|playwright|screenshot|"
    r"soffice|libreoffice|pandoc|export|remotion|chrome|chromium)\b"
    r"|(?:^|\s)(?:-o|--out\w*)(?:\s|=)|(?:^|\s)>{1,2}\s*[\w~./]")
# A command that changes directory first names its relative paths against a directory
# this reader cannot see, so only its absolute and home-relative paths are taken.
CD_RE = re.compile(r"(?:^|[;&|(]\s*)cd\s")


SEGMENT_RE = re.compile(r"&&|\|\||[;|\n]")


def output_paths(cmd: str, cwd: str) -> list[Path]:
    """The files a Bash command plausibly writes: per producing segment, the last media
    path it names.

    The last, because a producer's inputs come first — `ffmpeg -i raw.mov … out.mp4`,
    `remotion render Intro out/intro.mp4` — and reading every path as an output would
    draw `raw.mov` as a render that never landed. Only segments that are themselves
    producer-shaped count, so the `cp` after a render does not make its source an
    output. Relative paths are dropped when the command `cd`s first, and an output's
    directory has to exist: `$OUT/x.mp4` or a path inside a quoted script resolves to
    somewhere nothing could have written, and a "rendering" card for it would never
    clear.
    """
    hop = bool(CD_RE.search(cmd))
    out: list[Path] = []
    for segment in SEGMENT_RE.split(URL_RE.sub(" ", cmd)):
        if not PRODUCER_RE.search(segment):
            continue
        tokens = [m.group(1) for m in PATH_RE.finditer(segment)]
        if not tokens:
            continue
        token = tokens[-1]
        if hop and not token.startswith(("/", "~/")):
            continue
        p = resolve(token, cwd)
        if _is_dir(p.parent) and p not in out:
            out.append(p)
    return out


def _is_dir(path: Path) -> bool:
    # `Path.is_dir` raises on a name too long to stat rather than answering False, and
    # transcript text can hold any token at all.
    try:
        return path.is_dir()
    except OSError:
        return False

# The tool-result phrasing Claude Code uses for a command it moved to the background.
# Such a call resolves at once, long before its output exists, so its "result" is not
# the end of the render.
BACKGROUND_RE = re.compile(r"running in (?:the )?background", re.IGNORECASE)

# Files at or above this stream rather than download, and the caption says so: a
# 1.9 GB capture on a phone is a seek bar, not a transfer.
STREAM_BYTES = 100 * 1024 * 1024
# A picture under this is its own thumbnail. Above it, a phone loading the original to
# draw a 200-px tile pays for megapixels it never shows.
THUMB_ORIGINAL_BYTES = 600 * 1024
TOOL_TIMEOUT_S = 30

# A session's page may load files beside it — a contact sheet's frames, its CSS. Only
# these, only beneath the page's own directory, and never a dotfile.
PAGE_ASSET_EXTS = set(KINDS) | {"css", "js", "mjs", "json", "woff", "woff2", "ttf", "otf",
                                "txt", "vtt", "ico"}

_MIME_OVERRIDES = {
    "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
    "svg": "image/svg+xml", "webp": "image/webp", "avif": "image/avif",
    "m4a": "audio/mp4", "opus": "audio/ogg", "oga": "audio/ogg", "flac": "audio/flac",
    "html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8",
    "js": "text/javascript; charset=utf-8", "mjs": "text/javascript; charset=utf-8",
    "css": "text/css; charset=utf-8", "json": "application/json",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "woff2": "font/woff2", "woff": "font/woff", "vtt": "text/vtt",
}


def ext_of(path: str) -> str:
    return path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""


def kind_of(path: str) -> tuple[str, str] | None:
    """(type, word) for a path, or None when it is not media."""
    return KINDS.get(ext_of(path))


def content_type(path: str) -> str:
    ext = ext_of(path)
    if ext in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type("x." + ext) if ext else (None, None)
    return guessed or "application/octet-stream"


def needs_sandbox(path: str) -> bool:
    """A response the browser could run script in when opened as a document.

    An HTML page a session wrote, and an SVG, which is a document too. Both are sent
    with `Content-Security-Policy: sandbox`, which gives the page an opaque origin
    whether it is shown in the viewer's iframe or opened in a tab of its own, so its
    scripts cannot call the console's API with the operator's reach.
    """
    return ext_of(path) in ("html", "htm", "svg")


def resolve(token: str, cwd: str) -> Path:
    """A path token as written, made absolute against the session's directory."""
    p = Path(os.path.expanduser(token))
    if not p.is_absolute():
        p = Path(cwd or "/") / p
    return Path(os.path.normpath(p))


def paths_in(text: str, cwd: str) -> list[Path]:
    """Every media-extension path a text names, URLs removed first, in order, once each."""
    if not text:
        return []
    bare = URL_RE.sub(" ", text)
    out: list[Path] = []
    seen: set[str] = set()
    for m in PATH_RE.finditer(bare):
        p = resolve(m.group(1), cwd)
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def urls_in(text: str) -> list[str]:
    out: list[str] = []
    for m in URL_RE.finditer(text or ""):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


def file_size(path: Path) -> int | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_size if path.is_file() else None


def tildify(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


# ---- previews ----

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _cache_key(path: Path, what: str) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    raw = f"{path}|{st.st_size}|{st.st_mtime_ns}|{what}"
    return hashlib.sha1(raw.encode()).hexdigest()


def _run(argv: list[str]) -> bool:
    if not shutil.which(argv[0]):
        return False
    try:
        proc = subprocess.run(argv, capture_output=True, timeout=TOOL_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def _cached(path: Path, what: str, make) -> Path | None:
    """The cached preview for (path, what), rendering it once if absent."""
    key = _cache_key(path, what)
    if key is None:
        return None
    out = THUMBS / f"{key}.jpg"
    if out.is_file():
        return out
    with _lock_for(key):
        if out.is_file():
            return out
        THUMBS.mkdir(parents=True, exist_ok=True)
        tmp = THUMBS / f".{key}.{os.getpid()}.{threading.get_ident()}.jpg"
        try:
            ok = make(tmp)
            if ok and tmp.is_file() and tmp.stat().st_size:
                os.replace(tmp, out)
                return out
        finally:
            tmp.unlink(missing_ok=True)
    return None


# A 1x1 transparent PNG: the preview of a file that exists and could not be drawn.
BLANK_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000b49444154789c6360000200000500017a5eab3f0000000049454e44ae426082")


def thumbnail(path: Path, kind: str) -> Path | None:
    """A preview image for a tile, or None when the original should be shown instead
    (a small picture, an SVG) or no preview can be made."""
    if kind == "picture":
        size = file_size(path) or 0
        if size < THUMB_ORIGINAL_BYTES or ext_of(str(path)) in ("svg",):
            return None
        return _cached(path, "thumb", lambda tmp: _run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-frames:v", "1",
             "-vf", "scale='min(720,iw)':-2", "-q:v", "4", str(tmp)]))
    if kind == "video":
        def poster(tmp: Path) -> bool:
            # One second in skips a fade from black; a clip shorter than that has no
            # frame at 1 s, so the first frame is the fallback.
            for at in ("1", "0"):
                if _run(["ffmpeg", "-loglevel", "error", "-y", "-ss", at, "-i", str(path),
                         "-frames:v", "1", "-vf", "scale='min(720,iw)':-2", "-q:v", "4",
                         str(tmp)]):
                    return True
            return False
        return _cached(path, "poster", poster)
    if kind == "pdf":
        return pdf_page(path, 1, width=480)
    return None


def image_dims(head: bytes) -> tuple[int, int] | None:
    """A picture's width and height from the first bytes of its file: PNG, GIF, JPEG
    and WebP, or None for anything else or a header cut short."""
    try:
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            w, h = struct.unpack(">II", head[16:24])
            return w, h
        if head[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", head[6:10])
            return w, h
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            chunk = head[12:16]
            if chunk == b"VP8X":
                return (1 + int.from_bytes(head[24:27], "little"),
                        1 + int.from_bytes(head[27:30], "little"))
            if chunk == b"VP8 ":
                return (int.from_bytes(head[26:28], "little") & 0x3FFF,
                        int.from_bytes(head[28:30], "little") & 0x3FFF)
            if chunk == b"VP8L":
                bits = int.from_bytes(head[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            return None
        if head[:2] == b"\xff\xd8":
            i = 2
            while i + 9 <= len(head):
                if head[i] != 0xFF:
                    return None
                marker = head[i + 1]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", head[i + 5:i + 9])
                    return w, h
                i += 2 + struct.unpack(">H", head[i + 2:i + 4])[0]
    except struct.error:
        return None
    return None


# How much of an inline picture is decoded to find its dimensions: a JPEG's frame
# header can sit behind tens of kilobytes of metadata.
INLINE_HEAD_B64 = 96 * 1024


def inline_facts(entry: dict, block: object) -> None:
    """Size and dimensions of a picture held inline as base64, from its own bytes."""
    source = block.get("source") if isinstance(block, dict) else None
    data = source.get("data") if isinstance(source, dict) else None
    if not isinstance(data, str) or not data:
        return
    entry["size"] = len(data) * 3 // 4 - data[-2:].count("=")
    head_b64 = data[:INLINE_HEAD_B64 - INLINE_HEAD_B64 % 4]
    try:
        head = base64.b64decode(head_b64)
    except (ValueError, binascii.Error):
        return
    dims = image_dims(head)
    if dims and all(dims):
        entry["width"], entry["height"] = dims


def pdf_page(path: Path, page: int, width: int = 1400) -> Path | None:
    def render(tmp: Path) -> bool:
        stem = str(tmp)[:-4]
        return _run(["pdftoppm", "-jpeg", "-f", str(page), "-l", str(page),
                     "-scale-to", str(width), "-singlefile", str(path), stem])
    return _cached(path, f"page:{page}:{width}", render)


_meta_cache: dict[str, dict] = {}
META_CACHE_CAP = 4096


def details(path: Path, kind: str) -> dict:
    """The facts a caption states beyond the size: a video's length, a picture's
    dimensions, a PDF's page count. Cached by the same key as previews."""
    key = _cache_key(path, "meta:" + kind)
    if key is None:
        return {}
    if key in _meta_cache:
        return _meta_cache[key]
    if len(_meta_cache) > META_CACHE_CAP:
        _meta_cache.clear()      # a rewrite in place keys a new entry; nothing evicts the old
    out: dict = {}
    if kind in ("video", "audio", "picture") and shutil.which("ffprobe"):
        try:
            proc = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0" if kind != "audio" else "a:0",
                 "-show_entries", "stream=width,height:format=duration",
                 "-of", "default=noprint_wrappers=1", str(path)],
                capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)
            for line in proc.stdout.splitlines():
                k, _, v = line.partition("=")
                if k in ("width", "height") and v.isdigit():
                    out[k] = int(v)
                elif k == "duration" and kind != "picture":
                    try:
                        out["duration"] = round(float(v), 1)
                    except ValueError:
                        pass
        except (OSError, subprocess.TimeoutExpired):
            pass
    elif kind == "pdf":
        out["pages"] = pdf_pages(path) or None
    elif kind == "page":
        # A page's own <title> is what tells "contact-sheet.html" apart from every
        # other index.html a session writes.
        try:
            with path.open("rb") as fh:
                head = fh.read(65536).decode("utf-8", errors="replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S)
            if m and m.group(1).strip():
                out["title"] = " ".join(m.group(1).split())[:120]
        except OSError:
            pass
    _meta_cache[key] = out
    return out


def pdf_pages(path: Path) -> int:
    if not shutil.which("pdfinfo"):
        return 0
    try:
        proc = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True,
                              timeout=TOOL_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    m = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.M)
    return int(m.group(1)) if m else 0


def page_asset(page: Path, rel: str) -> Path | None:
    """A file a session's HTML page loads by a relative URL, or None.

    The one place the allowlist widens past the transcript, and why: a contact sheet
    that shows thirty-one frames names those frames in its own `<img src>`, not in the
    transcript, and a page served without them is a page of broken images. So a page
    may reach files *beneath its own directory*, of an asset type, never through a
    dotted segment — a page in a project's `out/` reaches `out/`'s frames and nothing
    above them.
    """
    if not rel or rel.startswith("/") or "\\" in rel:
        return None
    parts = rel.split("/")
    if len(parts) > PAGE_ASSET_DEPTH + 1:
        return None
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    if ext_of(rel) not in PAGE_ASSET_EXTS:
        return None
    try:
        root = page.parent.resolve()
        # A page written straight into the home directory, /tmp or / would otherwise
        # open every asset-typed file beneath it. Those directories hold everything,
        # so a page there gets no assets at all.
        if root in _broad_dirs():
            return None
        target = (root / rel).resolve()
        if root not in target.parents or not target.is_file():
            return None
    except OSError:
        return None
    return target


# How many directories below a page its assets may sit: `frames/001.png` is one.
PAGE_ASSET_DEPTH = 3


def _broad_dirs() -> set[Path]:
    home = Path.home().resolve()
    return {Path("/"), Path("/tmp").resolve(), home, *home.parents}


def byte_range(header: str, size: int):
    """One `Range: bytes=` span as inclusive (start, end), RFC 9110 §14.1.2.

    `None` means serve the whole file — a header this does not parse, or several ranges,
    which a server may answer with a 200 (§14.2). `"unsatisfiable"` means a 416.
    """
    m = re.fullmatch(r"\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*", header or "")
    if not m or (not m.group(1) and not m.group(2)):
        return None
    first, last = m.group(1), m.group(2)
    if not first:                       # a suffix: the last N bytes
        n = int(last)
        if n == 0:
            return "unsatisfiable"
        return (max(0, size - n), size - 1) if size else "unsatisfiable"
    start = int(first)
    if start >= size:
        return "unsatisfiable"
    end = min(int(last), size - 1) if last else size - 1
    if end < start:
        return None
    return start, end


# ---- uploads ----

UPLOAD_CAP = 512 * 1024 * 1024
_SAFE = re.compile(r"[^\w.\- ]+")


def _cut(text: str, limit: int) -> str:
    """`text` cut to at most `limit` UTF-8 bytes, never through a character."""
    return text.encode()[:limit].decode(errors="ignore")


def upload_target(name: str) -> Path:
    """Where an upload named `name` is written: its own name when free, numbered after.

    The name is kept rather than replaced by a stamp because it is what the session
    and the operator both read — `IMG_2041.jpg` in a turn says which photo it was.
    """
    base = _SAFE.sub("-", Path(name or "upload").name).strip(" .") or "upload"
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    # Room for "-NN" and the ".part" the upload is written through, under the 255
    # bytes NAME_MAX counts. Cut on UTF-8 bytes, not characters: `\w` keeps CJK and
    # accented letters, and 120 CJK characters are 360 bytes.
    stem, ext = _cut(stem, 180), _cut(ext, 16)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        candidate = UPLOADS / (f"{stem}-{n}" if n > 1 else stem)
        candidate = candidate.with_name(candidate.name + (f".{ext}" if ext else ""))
        # Reserved by creating it: two uploads of one name at once must not both see
        # it free and write through the same `.part`.
        try:
            os.close(os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return candidate
        except FileExistsError:
            n += 1


def is_upload(path: str) -> Path | None:
    """`path` as an upload this console wrote, or None. `/api/send` attaches only
    these, so the attach control can never be used to push an arbitrary file at a
    session through the bracketed-paste path."""
    try:
        p = Path(path).resolve()
        return p if UPLOADS.resolve() in p.parents and p.is_file() else None
    except (OSError, ValueError):     # a NUL, a name too long to stat
        return None
