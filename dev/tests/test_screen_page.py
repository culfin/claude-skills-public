"""screen-page.py wraps a screen fragment into a self-contained page that follows the host theme."""
import base64
import functools
import importlib.util
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "screen-page.py"


RESIZER = bool(shutil.which("sips") or importlib.util.find_spec("PIL"))


@functools.lru_cache(maxsize=None)
def screenshot_png(w, h, alpha=False):
    """A screenshot-like PNG: a soft background (no two rows alike) with dark text-like bars; alpha: RGBA with
    a transparent black top-left corner (a window shot's rounded corner or shadow)."""
    rng = random.Random(7)
    words = [(rng.randrange(60, w - 200), 24 * rng.randrange(2, h // 24 - 2), rng.randrange(20, 120)) for _ in range(30)]
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            px = bytes((180 + (x + 2 * y) * 60 // (w + 2 * h), 200 + x * y * 40 // (w * h), 235))
            row += (b"\0\0\0\0" if x < 200 and y < 200 else px + b"\xff") if alpha else px
        bpp = 4 if alpha else 3
        for x0, y0, n in words:
            if y0 <= y < y0 + 10:
                row[x0 * bpp:(x0 + n) * bpp] = (b"\x20\x20\x28\xff" if alpha else b"\x20\x20\x28") * n
        rows.append(b"\0" + bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if alpha else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))


def jpeg_width(data):
    i = 2
    while i < len(data):
        marker, size = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            return struct.unpack(">H", data[i + 7:i + 9])[0]
        i += 2 + size
    return None


def jpeg_pixel(data, x, y):
    """(r, g, b) of a JPEG pixel, by Pillow or by sips to BMP."""
    if importlib.util.find_spec("PIL"):
        import io
        from PIL import Image
        return Image.open(io.BytesIO(data)).convert("RGB").getpixel((x, y))
    d = Path(tempfile.mkdtemp())
    (d / "a.jpg").write_bytes(data)
    subprocess.run(["sips", "-s", "format", "bmp", str(d / "a.jpg"), "--out", str(d / "a.bmp")], capture_output=True, check=True)
    b = (d / "a.bmp").read_bytes()
    off, w, h, bpp = struct.unpack("<I", b[10:14])[0], *struct.unpack("<ii", b[18:26]), struct.unpack("<H", b[28:30])[0]
    row = (w * bpp // 8 + 3) // 4 * 4
    i = off + (h - 1 - y if h > 0 else y) * row + x * bpp // 8
    return b[i + 2], b[i + 1], b[i]


class ScreenPageTests(unittest.TestCase):
    def run_page(self, body, *args, png=None, cmd=(), env=None):
        d = Path(tempfile.mkdtemp())
        (d / "src").mkdir()
        if png:
            (d / "src" / "shot.png").write_bytes(png)
        frag = d / "src" / "12-export.html"
        frag.write_text(body)
        r = subprocess.run([sys.executable, *cmd, str(SCRIPT), str(frag), "--dir", str(d), *args],
                           capture_output=True, text=True, env=env)
        return r, d

    @unittest.skipUnless(RESIZER, "neither sips nor Pillow")
    def test_large_screenshot_becomes_a_small_jpeg_under_the_page_limit(self):
        png = screenshot_png(1800, 1100)
        self.assertGreater(len(png), 60_000)
        r, d = self.run_page('<h2>Cart</h2><img src="shot.png">', png=png)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = Path(r.stdout.strip()).read_text()
        m = re.search(r'src="data:image/jpeg;base64,([^"]+)"', page)
        self.assertTrue(m, page[:300])
        self.assertLessEqual(jpeg_width(base64.b64decode(m.group(1))), 900)
        self.assertLess(len(page.encode()), 40 * 1024)          # html_render takes the page inline
        self.assertEqual(r.stderr, "")

    @unittest.skipUnless(RESIZER, "neither sips nor Pillow")
    def test_transparent_parts_become_white_not_black(self):
        r, d = self.run_page('<h2>Cart</h2><img src="shot.png">', png=screenshot_png(1800, 1100, alpha=True))
        self.assertEqual(r.returncode, 0, r.stderr)
        m = re.search(r'src="data:image/jpeg;base64,([^"]+)"', Path(r.stdout.strip()).read_text())
        self.assertTrue(m)
        self.assertGreater(min(jpeg_pixel(base64.b64decode(m.group(1)), 20, 20)), 200)

    def test_without_a_resizer_the_original_stays_and_the_size_is_named(self):
        png = screenshot_png(1800, 1100)
        env = dict(os.environ, PATH="/nonexistent")             # no sips; -S: no Pillow
        r, d = self.run_page('<h2>Cart</h2><img src="shot.png">', png=png, cmd=("-S",), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        page = Path(r.stdout.strip()).read_text()
        self.assertIn('src="data:image/png;base64,', page)
        self.assertRegex(r.stderr, r"\d+ KB.*40 KB.*attach")

    def test_wraps_fragment_with_theme_styles_and_embedded_images(self):
        r, d = self.run_page('<h2>Export <b>here</b></h2><img src="shot.png"><img src="gone.png">'
                             '<img src="https://x/y.png">', png=b"\x89PNG\r\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = Path(r.stdout.strip())
        self.assertEqual(out, d / "12-export.html")
        page = out.read_text()
        self.assertIn("<title>Export here</title>", page)
        self.assertIn('src="data:image/png;base64,iVBORw0K"', page)  # html_render loads no local paths
        self.assertIn(f'src="{d / "src" / "gone.png"}"', page)
        self.assertIn('src="https://x/y.png"', page)
        self.assertIn(":where(:root)", page)          # fallbacks only where no theme sets them
        self.assertIn("--accent: var(--primary)", page)
        self.assertNotRegex(page, r"(?:html|body)\s*\{[^}]*background")  # html_render frame rule

    def test_refuses_a_full_page(self):
        r, _ = self.run_page("<html><body>x</body></html>")
        self.assertEqual(r.returncode, 2)

    def test_name_option(self):
        r, d = self.run_page("<h2>x</h2>", "--name", "other")
        self.assertEqual(Path(r.stdout.strip()), d / "other.html")


if __name__ == "__main__":
    unittest.main()
