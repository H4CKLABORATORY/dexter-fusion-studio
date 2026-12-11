"""Tests for fusion-media-info-gray-label (offscreen Qt, real projects).

media.probe already kept the video stream's pix_fmt, and the
media list info line built by StudioWindow.open_project named
the pixel format depth through _pix_fmt_text, its alpha plane
through _pix_fmt_alpha_text and its chroma subsampling through
the chroma helpers, but every helper discards that a gray
format carries no chroma plane at all, and the line named only
the coded size, duration, rate, audio presence, codecs,
channels, sample rate, bit rates, rotation, display aspect,
color range, colorimetry, color space, pixel format depth,
scan, alpha plane and chroma subsamplings: a color 4:2:0
source and the same content encoded monochrome read
byte-identical there (measured probe: Matroska twins of the
same content differing only in the coded pixel format, with
the color range forced equal on both twins so the range
suffix cannot tell them apart -- ffprobe pix_fmt yuv420p vs
gray under the same FFV1 codec -- SAME_MEDIA_GRAY=True;
Matroska carries no per-stream bit rate, so no line names
one). The line must name a monochrome source as 'monocromo',
after the chroma410 suffix; any other source must keep the
exact previous line.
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
    from fusion.studio_qt import StudioWindow, _pix_fmt_gray_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_gray_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoGrayLabelTests(unittest.TestCase):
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

    def test_410_source_keeps_exact_line(self):
        line, info = self._media_line('c410', 'yuv410p')
        self.assertEqual(info['pix_fmt'], 'yuv410p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:1:0')

    def test_gray_source_labels_monochrome(self):
        line, info = self._media_line('gray', 'gray')
        self.assertEqual(info['pix_fmt'], 'gray')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · monocromo')

    def test_gray10_source_labels_depth_and_monochrome(self):
        line, info = self._media_line('gray10', 'gray10le')
        self.assertEqual(info['pix_fmt'], 'gray10le')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 10 bits · monocromo')

    def test_gray_line_differs(self):
        base = self._media_line('plain2', 'yuv420p')[0]
        self.assertNotEqual(base, self._media_line('grayb', 'gray')[0])

    def test_helper_values(self):
        self.assertEqual(_pix_fmt_gray_text('gray'), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text(' gray '), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text('gray10le'), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text('gray16be'), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text('monow'), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text('monob'), 'monocromo')
        self.assertEqual(_pix_fmt_gray_text('yuv420p'), '')
        self.assertEqual(_pix_fmt_gray_text('yuv410p'), '')
        self.assertEqual(_pix_fmt_gray_text('yuva420p'), '')
        self.assertEqual(_pix_fmt_gray_text('rgba'), '')
        self.assertEqual(_pix_fmt_gray_text(''), '')
        self.assertEqual(_pix_fmt_gray_text(None), '')
        self.assertEqual(_pix_fmt_gray_text(1), '')
        self.assertEqual(_pix_fmt_gray_text(True), '')


if __name__ == '__main__':
    unittest.main()
