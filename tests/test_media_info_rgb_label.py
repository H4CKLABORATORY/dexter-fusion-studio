"""Tests for fusion-media-info-rgb-label (offscreen Qt, real projects).

media.probe already kept the video stream's pix_fmt, and the
media list info line built by StudioWindow.open_project named
the pixel format depth through _pix_fmt_text, its alpha plane
through _pix_fmt_alpha_text, its chroma subsampling through
the chroma helpers and its monochrome nature through
_pix_fmt_gray_text, but every helper discards that an RGB
format stores its components as red, green and blue samples
with no YUV conversion or chroma subsampling at all, and the
line named only the coded size, duration, rate, audio
presence, codecs, channels, sample rate, bit rates, rotation,
display aspect, color range, colorimetry, color space, pixel
format depth, scan, alpha plane, chroma subsamplings and
monochrome nature: a YUV 4:2:0 source and the same content
encoded RGB read byte-identical there (measured probe:
Matroska twins of the same content differing only in the
coded pixel format, with the color range forced equal on
both twins so the range suffix cannot tell them apart --
ffprobe pix_fmt yuv420p vs bgr0, the pix_fmt FFV1 stores a
requested rgb24 or gbrp in, under the same FFV1 codec --
SAME_MEDIA_RGB=True; a requested rgb48le stores as gbrp16le
and differed only by its depth suffix, and a requested rgba
stores as bgra and differed only by its alpha suffix;
Matroska carries no per-stream bit rate, so no line names
one). The line must name an RGB source as 'RGB', after the
gray suffix; any other source must keep the exact previous
line.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fusion.media import probe
from fusion.project import create_project

try:
    from PySide6.QtWidgets import QApplication
    from fusion.studio_qt import StudioWindow, _pix_fmt_rgb_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_rgb_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoRgbLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _media_line(self, tag, pix_fmt):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / f'src_{tag}.mkv'
            subprocess.run(
                ['ffmpeg', '-hide_banner', '-loglevel', 'error',
                 '-nostdin', '-y', '-f', 'lavfi',
                 '-i', 'testsrc2=size=320x180:rate=24',
                 '-t', '2.0', '-c:v', 'ffv1',
                 '-pix_fmt', pix_fmt, '-color_range', 'tv', str(src)],
                check=True)
            folder, _ = create_project(root / 'ws', f'P{tag}', str(src),
                                       profile='freefire_short',
                                       platform='youtube')
            win = StudioWindow()
            try:
                win.open_project(folder)
                self.app.processEvents()
                return win.media_list.item(1).text(), probe(src)
            finally:
                win.close()

    def test_420_source_keeps_exact_line(self):
        line, info = self._media_line('plain', 'yuv420p')
        self.assertEqual(info['pix_fmt'], 'yuv420p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1')

    def test_422_source_keeps_exact_line(self):
        line, info = self._media_line('c422', 'yuv422p')
        self.assertEqual(info['pix_fmt'], 'yuv422p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:2:2')

    def test_gray_source_keeps_exact_line(self):
        line, info = self._media_line('gray', 'gray')
        self.assertEqual(info['pix_fmt'], 'gray')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · monocromo')

    def test_rgb_source_labels_rgb(self):
        line, info = self._media_line('rgb', 'rgb24')
        self.assertEqual(info['pix_fmt'], 'bgr0')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · GBR · RGB')

    def test_rgb48_source_labels_depth_and_rgb(self):
        line, info = self._media_line('rgb48', 'rgb48le')
        self.assertEqual(info['pix_fmt'], 'gbrp16le')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · GBR · 16 bits · RGB')

    def test_rgba_source_labels_alpha_and_rgb(self):
        line, info = self._media_line('rgba', 'rgba')
        self.assertEqual(info['pix_fmt'], 'bgra')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · GBR · con alfa · RGB')

    def test_rgb_line_differs(self):
        base = self._media_line('plain2', 'yuv420p')[0]
        self.assertNotEqual(base, self._media_line('rgbb', 'rgb24')[0])

    def test_helper_values(self):
        for fmt in ('rgb24', ' rgb24 ', 'bgr24', 'bgr0', 'gbrp',
                    'gbrp10le', 'gbrap', 'rgb48le', 'bgr48le', 'rgba',
                    'bgra', 'argb', 'abgr', 'rgba64le', 'x2rgb10le'):
            self.assertEqual(_pix_fmt_rgb_text(fmt), 'RGB', fmt)
        for fmt in ('yuv420p', 'yuv444p', 'yuva420p', 'gray',
                    'gray10le', 'pal8', 'nv12', ''):
            self.assertEqual(_pix_fmt_rgb_text(fmt), '', fmt)
        self.assertEqual(_pix_fmt_rgb_text(None), '')
        self.assertEqual(_pix_fmt_rgb_text(1), '')
        self.assertEqual(_pix_fmt_rgb_text(True), '')


if __name__ == '__main__':
    unittest.main()
