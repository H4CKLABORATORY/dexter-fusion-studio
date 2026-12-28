"""Tests for fusion-media-info-chroma-label (offscreen Qt, real projects).

media.probe already kept the video stream's pix_fmt, and the
media list info line built by StudioWindow.open_project named
its depth through _pix_fmt_text and its alpha plane through
_pix_fmt_alpha_text, but both helpers discard the chroma
subsampling the middle digits of the format name carry, and
the line named only the coded size, duration, rate, audio
presence, codecs, channels, sample rate, bit rates, rotation,
display aspect, color range, colorimetry, color space, pixel
format depth, scan and alpha plane: a 4:2:0 source and the
same content encoded 4:2:2 or 4:4:4 (camera and master
formats that keep the chroma resolution a 4:2:0 render
throws away) read byte-identical there (measured probe:
Matroska twins of the same content differing only in the
coded pixel format -- ffprobe pix_fmt yuv420p vs yuv422p and
yuv444p under the same FFV1 codec -- SAME_MEDIA_422=True,
SAME_MEDIA_444=True; Matroska carries no per-stream bit rate,
so no line names one). The line must name a subsampling
richer than 4:2:0 as '4:2:2' / '4:4:4', after the alpha
suffix; a 4:2:0 source must keep the exact previous line.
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
    from fusion.studio_qt import StudioWindow, _pix_fmt_chroma_text
except ImportError:
    QApplication = None
    StudioWindow = None
    _pix_fmt_chroma_text = None


@unittest.skipIf(QApplication is None, 'PySide6 not installed')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),
                     'FFmpeg required')
class MediaInfoChromaLabelTests(unittest.TestCase):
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

    def test_422_source_labels_its_subsampling(self):
        line, info = self._media_line('c422', 'yuv422p')
        self.assertEqual(info['pix_fmt'], 'yuv422p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:2:2')

    def test_444_source_labels_its_subsampling(self):
        line, info = self._media_line('c444', 'yuv444p')
        self.assertEqual(info['pix_fmt'], 'yuv444p')
        self.assertEqual(line,
                         '◷  320×180 · 2.0s · 24 fps · sin audio · ffv1'
                         ' · 4:4:4')

    def test_chroma_lines_differ(self):
        base = self._media_line('plain2', 'yuv420p')[0]
        self.assertNotEqual(base, self._media_line('c422b', 'yuv422p')[0])
        self.assertNotEqual(base, self._media_line('c444b', 'yuv444p')[0])

    def test_helper_values(self):
        self.assertEqual(_pix_fmt_chroma_text('yuv422p'), '4:2:2')
        self.assertEqual(_pix_fmt_chroma_text('yuv422p10le'), '4:2:2')
        self.assertEqual(_pix_fmt_chroma_text('yuvj422p'), '4:2:2')
        self.assertEqual(_pix_fmt_chroma_text('yuva422p'), '4:2:2')
        self.assertEqual(_pix_fmt_chroma_text('yuv444p'), '4:4:4')
        self.assertEqual(_pix_fmt_chroma_text('yuv444p12le'), '4:4:4')
        self.assertEqual(_pix_fmt_chroma_text('yuvj444p'), '4:4:4')
        self.assertEqual(_pix_fmt_chroma_text('yuva444p10le'), '4:4:4')
        self.assertEqual(_pix_fmt_chroma_text(' yuv422p '), '4:2:2')
        self.assertEqual(_pix_fmt_chroma_text('yuv420p'), '')
        self.assertEqual(_pix_fmt_chroma_text('yuv420p10le'), '')
        self.assertEqual(_pix_fmt_chroma_text('yuva420p'), '')
        self.assertEqual(_pix_fmt_chroma_text('yuv440p'), '')
        self.assertEqual(_pix_fmt_chroma_text('gray'), '')
        self.assertEqual(_pix_fmt_chroma_text('rgba'), '')
        self.assertEqual(_pix_fmt_chroma_text(''), '')
        self.assertEqual(_pix_fmt_chroma_text(None), '')
        self.assertEqual(_pix_fmt_chroma_text(1), '')
        self.assertEqual(_pix_fmt_chroma_text(True), '')


if __name__ == '__main__':
    unittest.main()
