#!/usr/bin/env python3
"""Wraps a screen fragment (companion-screens.md building blocks) into a self-contained HTML page.

    python3 screen-page.py FRAGMENT.html [--name NAME] [--dir DIR]

Writes DIR/NAME.html (DIR default: ${TMPDIR:-/tmp}/dev-screens/<repo name>/, outside the repo; NAME
default: the fragment's file name) and prints its absolute path. Relative <img src> files (resolved next to
the fragment) are embedded as data: URLs, since a page shown by html_render loads no local paths; a missing
file keeps its absolute path. A large image (over 900 px wide or 50 KB) is embedded as a JPEG at most 900 px
wide (Pillow, else macOS sips; neither works → the original). A page over 40 KB is too large for html_render:
a note on stderr says so; attach the page instead (companion.md, Show screen step 3).

Colours follow the host theme variables (html_render's base sheet); the :where(:root) fallbacks apply only
where no theme sets them (a static file opened in a browser). No background on html/body, no outer card:
html_render's frame rules.
"""
import argparse
import base64
import io
import mimetypes
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

MAX_WIDTH = 900          # px of an embedded screenshot
KEEP_BYTES = 50_000      # smaller images (icons, small shots) stay as they are
PAGE_LIMIT_KB = 40       # html_render takes the page inline; above this, attach it

STYLE = """
:where(:root) { --background:#fff; --foreground:#1d1d1f; --card:#f5f5f7; --secondary:#e5e5e7;
  --muted-foreground:#6e6e73; --border:#d1d1d6; --primary:#0a66d8; --destructive:#c4161c;
  --success:#1f8a3b; --warning:#b25e00; --radius:8px;
  --font-sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
@media (prefers-color-scheme: dark) { :where(:root) { --background:#1c1c1e; --foreground:#f5f5f7;
  --card:#2c2c2e; --secondary:#3a3a3c; --muted-foreground:#a1a1a6; --border:#48484a; --primary:#3d8bff;
  --destructive:#ff6961; --success:#4cd964; --warning:#ffb340; } }
:root { --accent: var(--primary); --error: var(--destructive); --bg-secondary: var(--card);
  --bg-tertiary: var(--secondary); --text-secondary: var(--muted-foreground);
  --text-tertiary: var(--muted-foreground); }
body { font-family: var(--font-sans); color: var(--foreground); margin: 0; line-height: 1.45; }
h2 { font-size: 1.25rem; font-weight: 600; margin: 0 0 .4rem; }
h3 { font-size: 1rem; margin: 0 0 .25rem; }
.subtitle { color: var(--text-secondary); margin: 0 0 1rem; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; }
.card { border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; background: var(--bg-secondary); }
.card-image { background: var(--bg-tertiary); aspect-ratio: 16/10; display: flex; align-items: center; justify-content: center; }
.card-body { padding: 1rem; }
.card-body p { color: var(--text-secondary); font-size: .85rem; margin: 0; }
.mockup { border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; margin-bottom: 1rem; }
.mockup-header { background: var(--bg-tertiary); padding: .5rem 1rem; font-size: .8rem; font-weight: 600; color: var(--text-secondary); }
.mockup-body { padding: 1rem; }
.split { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; }
.mock-content { padding: 1rem; flex: 1; }
.mock-button { background: var(--accent); color: #fff; border: none; padding: .45rem .9rem; border-radius: 6px; font-size: .85rem; }
img { max-width: 100%; }
"""

PAGE = '<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{title}</title><style>{style}</style></head>\n<body>\n{body}\n</body></html>\n'


def width(data):
    """Pixel width of a PNG or JPEG, else None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">I", data[16:20])[0]
    i = 2 if data[:2] == b"\xff\xd8" else len(data)
    while i + 9 < len(data) and data[i] == 0xFF:
        marker, size = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return struct.unpack(">H", data[i + 7:i + 9])[0]
        i += 2 + size
    return None


def shrink(path, data):
    """A JPEG at most MAX_WIDTH wide for a large image, or None (small, or no resizer works)."""
    w = width(data)
    if (w is not None and w <= MAX_WIDTH) and len(data) <= KEEP_BYTES:
        return None
    if w is None and len(data) <= KEEP_BYTES:
        return None
    out = None
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))   # the re-save drops the EXIF rotation
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            im = im.convert("RGBA")                     # transparent parts on white, as sips does, not black
            im = Image.alpha_composite(Image.new("RGBA", im.size, (255, 255, 255, 255)), im)
        im = im.convert("RGB")
        if im.width > MAX_WIDTH:
            im = im.resize((MAX_WIDTH, max(1, round(im.height * MAX_WIDTH / im.width))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=70, optimize=True)
        out = buf.getvalue()
    except Exception:                                   # no Pillow or an unreadable image: try sips
        sips = shutil.which("sips")
        if sips:
            with tempfile.TemporaryDirectory() as t:
                dst = os.path.join(t, "shot.jpg")
                cmd = [sips, "-s", "format", "jpeg", "-s", "formatOptions", "70"]
                if w and w > MAX_WIDTH:                 # unknown width: re-encode only (-Z would upscale)
                    cmd += ["--resampleWidth", str(MAX_WIDTH)]
                try:
                    r = subprocess.run(cmd + [path, "--out", dst], capture_output=True, timeout=60)
                    if r.returncode == 0 and os.path.isfile(dst):
                        with open(dst, "rb") as f:
                            out = f.read()
                except (OSError, subprocess.SubprocessError):
                    pass
    return out if out and len(out) < len(data) else None


def repo_name(cwd):
    r = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return os.path.basename(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else "screens"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fragment")
    ap.add_argument("--name")
    ap.add_argument("--dir")
    a = ap.parse_args()
    src = os.path.abspath(a.fragment)
    try:
        body = open(src, encoding="utf-8").read()
    except OSError as e:
        print(f"screen-page: cannot read {src}: {e}", file=sys.stderr)
        return 2
    if re.search(r"<html|<head", body, re.I):
        print("screen-page: pass a fragment (no <html>/<head>), not a page", file=sys.stderr)
        return 2
    base = os.path.dirname(src)

    def absolute(m):
        url = m.group(2)
        if re.match(r"^(?:[a-z][a-z0-9+.-]*:|/|#)", url, re.I):
            return m.group(0)
        path = os.path.normpath(os.path.join(base, url))
        mime = mimetypes.guess_type(path)[0]
        if mime and mime.startswith("image/") and os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read()
            small = shrink(path, data) if mime != "image/svg+xml" else None
            if small:
                mime, data = "image/jpeg", small
            path = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        return f'{m.group(1)}{path}{m.group(3)}'

    body = re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', absolute, body, flags=re.I)
    out_dir = a.dir or os.path.join(os.environ.get("TMPDIR", "/tmp"), "dev-screens", repo_name(os.getcwd()))
    os.makedirs(out_dir, exist_ok=True)
    name = a.name or os.path.splitext(os.path.basename(src))[0]
    title = re.search(r"<h2[^>]*>(.*?)</h2>", body, re.S)
    out = os.path.join(os.path.abspath(out_dir), f"{name}.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(PAGE.format(title=re.sub(r"<[^>]+>", "", title.group(1)).strip() if title else name,
                            style=STYLE, body=body))
    print(out)
    size = os.path.getsize(out)
    if size > PAGE_LIMIT_KB * 1024:
        print(f"screen-page: {-(-size // 1024)} KB, over the {PAGE_LIMIT_KB} KB html_render takes: attach the page instead"
              " (companion.md, Show screen step 3)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
