"""Tests for fusion-media-info-chroma410-label (offscreen Qt, real projects).

media.probe already kept the video stream's pix_fmt, and the
media list info line built by StudioWindow.open_project named
a chroma subsampling richer than 4:2:0 through
_pix_fmt_chroma_text, a 4:1:1 subsampling through
_pix_fmt_chroma411_text and a 4:4:0 subsampling through
_pix_fmt_chroma440_text, but every helper discards the 4:1:0
subsampling the middle digits of the format name carry (a
quarter of the chroma resolution of 4:2:0 in each axis), and
the line named only the coded size, duration, rate, audio
presence, codecs, channels, sample rate, bit rates,
rotation, display aspect, color range, colorimetry, color
space, pixel format depth, scan, alpha plane, richer
chroma, 4:1:1 chroma and 4:4:0 chroma: a 4:2:0 source and
the same content encoded 4:1:0 read byte-identical there
(measured probe: Matroska twins of the same content
differing only in the coded pixel format -- ffprobe
pix_fmt yuv420p vs yuv410p under the same FFV1 codec --
SAME_MEDIA_410=True; Matroska carries no per-stream bit
rate, so no line names one). The line must name a 4:1:0
subsampling as '4:1:0', after the chroma440 suffix; any
other source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _pix_fmt_chroma410_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_chroma410_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoChroma410LabelTests(unittest.TestCase):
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
                 '-pix_fmt', pix_fmt, str(src)], check=True)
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

    def test_411_source_keeps_exact_line(self):
        line, info = self._media_line('c411', 'yuv411p')
        self.assertEqual(info['pix_fmt'], 'yuv411p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:1:1')

    def test_440_source_keeps_exact_line(self):
        line, info = self._media_line('c440', 'yuv440p')
        self.assertEqual(info['pix_fmt'], 'yuv440p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:4:0')

    def test_410_source_labels_its_subsampling(self):
        line, info = self._media_line('c410', 'yuv410p')
        self.assertEqual(info['pix_fmt'], 'yuv410p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:1:0')

    def test_410_line_differs(self):
        base = self._media_line('plain2', 'yuv420p')[0]
        self.assertNotEqual(base, self._media_line('c410b', 'yuv410p')[0])

    def test_helper_values(self):
        self.assertEqual(_pix_fmt_chroma410_text('yuv410p'), '4:1:0')
        self.assertEqual(_pix_fmt_chroma410_text(' yuv410p '), '4:1:0')
        self.assertEqual(_pix_fmt_chroma410_text('yuv420p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('yuv422p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('yuv444p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('yuv411p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('yuv440p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('yuvj410p'), '')
        self.assertEqual(_pix_fmt_chroma410_text('gray'), '')
        self.assertEqual(_pix_fmt_chroma410_text('rgba'), '')
        self.assertEqual(_pix_fmt_chroma410_text(''), '')
        self.assertEqual(_pix_fmt_chroma410_text(None), '')
        self.assertEqual(_pix_fmt_chroma410_text(1), '')
        self.assertEqual(_pix_fmt_chroma410_text(True), '')


if __name__ == '__main__':
    unittest.main()
